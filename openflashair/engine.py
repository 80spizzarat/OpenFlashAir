from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .client import FlashAirClient, FlashAirError, RemoteFile
from .history import HistoryRecord, SuccessfulTransfers, TransferHistory, legacy_completed
from .naming import FilenamePolicy
from .staging import StagingUse, maintain_staging

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".orf", ".nef", ".cr2", ".cr3", ".arw", ".dng", ".tif", ".tiff", ".png", ".heif", ".heic", ".mp4", ".mov"}

@dataclass(frozen=True)
class SyncOptions:
    extensions: frozenset[str] = field(default_factory=lambda: frozenset(PHOTO_EXTENSIONS))
    excluded_directories: frozenset[str] = field(default_factory=lambda: frozenset({"/dcim/100__tsb"}))
    @classmethod
    def photos(cls): return cls()
    @classmethod
    def jpeg_only(cls): return cls(frozenset({".jpg", ".jpeg"}))
    @classmethod
    def custom(cls, extensions): return cls(frozenset(x.lower() if x.startswith(".") else "." + x.lower() for x in extensions))
    def accepts(self, item: RemoteFile) -> bool:
        path = item.path.replace("\\", "/").rstrip("/").lower()
        if any(path == d or path.startswith(d + "/") for d in self.excluded_directories): return False
        return Path(item.path).suffix.lower() in self.extensions

@dataclass(frozen=True)
class SyncResult:
    discovered: int; downloaded: int; skipped: int; failed: int

class SyncEngine:
    def __init__(self, client: FlashAirClient, destination: Path, staging: Path, history_path: Path | None = None, naming: FilenamePolicy | None = None, progress=None, *, successful_history: Path | None = None,
                 source_identity: str = "", legacy_history_paths=(), force_redownload: bool = False):
        self.client, self.destination, self.staging = client, Path(destination), Path(staging)
        self._history_path = Path(history_path) if history_path is not None else self.staging / "history.sqlite3"
        self._history = None
        self._stage_use = None
        maintain_staging(self.staging)
        self.successes = SuccessfulTransfers(successful_history) if successful_history else None
        self.source_identity = source_identity
        self.legacy_history_paths = tuple(Path(p) for p in legacy_history_paths)
        self.force_redownload = force_redownload
        self.paused = False
        self.last_errors: list[str] = []
        self.last_network_error = False
        self.last_inventory: list[RemoteFile] = []
        self.naming = naming or FilenamePolicy()
        self.progress = progress

    def _prepare_staging(self):
        if self._stage_use is None:
            self._stage_use = StagingUse(self.staging).__enter__()

    @property
    def history(self):
        if self._history is None:
            if self._history_path.parent == self.staging:
                self._prepare_staging()
            self._history = TransferHistory(self._history_path)
        return self._history

    def _progress(self, event, **values):
        if self.progress is not None:
            try: self.progress(event, **values)
            except Exception: pass  # telemetry never alters transfer safety

    def _already_downloaded(self, remote, key_time):
        if self.successes or self.force_redownload:
            # FlashAir listings lack stable per-content identifiers. Recheck bytes to detect reused names.
            return False
        if self._history is None and not self._history_path.is_file(): return False
        old=self.history.completed(remote.path,remote.size,key_time)
        return bool(old and Path(old.destination).is_file() and Path(old.destination).stat().st_size == remote.size)

    def pause(self): self.paused = True
    def resume(self): self.paused = False
    def close(self):
        try:
            if self._history is not None:
                self._history.close()
                self._history = None
        finally:
            try:
                if self.successes:
                    self.successes.close()
                    self.successes = None
            finally:
                if self._stage_use is not None:
                    self._stage_use.__exit__()
                    self._stage_use = None
                else:
                    maintain_staging(self.staging, remove_empty=True)
    def __enter__(self): return self
    def __exit__(self, *_): self.close()
    def scan_now(self, options: SyncOptions) -> SyncResult:
        # Keep the single authoritative listing for callers that need to reconcile UI state.
        # It avoids a second card scan after a successful polling pass.
        self.last_inventory=list(self.client.discover())
        return self.download_files(self.last_inventory, options)

    def download_files(self, remotes, options: SyncOptions) -> SyncResult:
        """Transfer an explicitly ordered iterable using the same safety checks as a scan."""
        self.last_errors = []
        self.last_network_error = False
        discovered = downloaded = skipped = failed = 0
        remotes=list(remotes)
        keys=set()
        if self.progress:
            for remote in remotes:
                stamp=remote.modified_utc.isoformat() if remote.modified_utc else None
                if options.accepts(remote) and not self._already_downloaded(remote,stamp):
                    keys.add((remote.path,remote.size,stamp))
        pending=len(keys); ordinals={}
        for sequence, remote in enumerate(remotes, 1):
            if remote.is_directory or remote.size <= 0 or not options.accepts(remote): continue
            discovered += 1
            if self.paused: break
            key_time = remote.modified_utc.isoformat() if remote.modified_utc else None
            if self._already_downloaded(remote,key_time):
                skipped += 1; continue
            identity=(remote.path,remote.size,key_time)
            if identity not in ordinals: ordinals[identity]=len(ordinals)+1
            self._progress('start',current=ordinals[identity],total=pending,path=remote.path,size=remote.size)
            try:
                if self._transfer(remote, key_time, sequence): downloaded += 1
                else: skipped += 1
                self._progress('finished',success=True)
            except Exception as exc:
                if isinstance(exc,FlashAirError): self.last_network_error=True
                self.last_errors.append(f"{remote.path}: {type(exc).__name__}: {exc}")
                failed += 1
                self._progress('finished',success=False)
        self._progress('idle',cancelled=self.paused)
        return SyncResult(discovered, downloaded, skipped, failed)

    @staticmethod
    def _digest(path):
        with path.open('rb') as handle:
            return hashlib.file_digest(handle, 'sha256').hexdigest()

    def _record(self, remote, key_time, digest, final):
        record = HistoryRecord(remote.path, remote.size, key_time, digest, str(final), "completed")
        self.history.record(record)
        if self.successes:
            self.successes.record(self.source_identity, record)

    def _transfer(self, remote: RemoteFile, key_time: str | None, sequence: int) -> bool:
        self.destination.mkdir(parents=True, exist_ok=True)
        if self.progress is not None and isinstance(self.client, FlashAirClient):
            data = self.client.fetch(remote.path, progress=lambda received, attempt:
                                     self._progress('bytes', received=received, attempt=attempt))
        else:
            data = self.client.fetch(remote.path)
        if len(data) != remote.size:
            raise IOError(f"size changed/incomplete: {remote.path}")
        digest = hashlib.sha256(data).hexdigest()
        if self.successes and not self.force_redownload:
            if self.successes.contains(self.source_identity, remote.path, digest):
                return False
            for db_path in self.legacy_history_paths:
                old = legacy_completed(db_path, remote.path, remote.size, key_time)
                if old and old.sha256 == digest:
                    try:
                        old_path = Path(old.destination)
                        if old_path.stat().st_size != remote.size or self._digest(old_path) != digest:
                            continue
                    except OSError:
                        continue
                    self.successes.record(self.source_identity, old)
                    return False

        desired = self.destination / self.naming.render(remote, sequence)
        final = desired
        if final.exists() and not self.force_redownload and final.is_file() and self._digest(final) == digest:
            self._record(remote, key_time, digest, final)
            return True
        if final.exists():
            if self.force_redownload:
                for number in range(1, 10001):
                    candidate = desired.with_name(f"{desired.stem}__copy{number}{desired.suffix}")
                    if not candidate.exists():
                        final = candidate
                        break
                else:
                    raise FileExistsError("Too many intentional copies")
            else:
                final = desired.with_name(f"{desired.stem}__{digest[:12]}{desired.suffix}")
                if final.exists():
                    if not final.is_file() or self._digest(final) != digest:
                        raise FileExistsError(f"collision at {final}")
                    self._record(remote, key_time, digest, final)
                    return True
        # Stage on the same volume and publish without overwriting another file.
        # On Windows rename is exclusive; on POSIX link is exclusive.
        self._prepare_staging()
        fd, temp_name = tempfile.mkstemp(suffix='.part', dir=self.staging)
        temp = Path(temp_name)
        try:
            with os.fdopen(fd, 'wb') as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            if temp.stat().st_size != remote.size or self._digest(temp) != digest:
                raise IOError("staging verification failed")
            if os.name == 'nt':
                os.rename(temp, final)
            else:
                os.link(temp, final)
            if final.stat().st_size != remote.size or self._digest(final) != digest:
                raise IOError("final verification failed")
            self._record(remote, key_time, digest, final)
            return True
        finally:
            temp.unlink(missing_ok=True)
