"""Best-effort housekeeping for the app's reserved destination child only."""
from __future__ import annotations

from contextlib import suppress
import os
from pathlib import Path
import stat
import tempfile
from threading import RLock

STAGING_NAME = '.openflashair-staging'
_HIDDEN = 0x2
_NORMAL = 0x80
_REPARSE = 0x400
_INVALID = 0xFFFFFFFF
_GUARD = RLock()
_ACTIVE: dict[Path, int] = {}


def _ordinary_staging(path: Path) -> bool:
    if not path.is_absolute() or path.name != STAGING_NAME:
        return False
    try:
        info = path.lstat()
        return stat.S_ISDIR(info.st_mode) and not (
            getattr(info, 'st_file_attributes', 0) & _REPARSE
        )
    except OSError:
        return False


def _hide_windows_directory(path: Path) -> None:
    if os.name != 'nt':
        return
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    get_attributes = kernel.GetFileAttributesW
    get_attributes.argtypes = (wintypes.LPCWSTR,)
    get_attributes.restype = wintypes.DWORD
    set_attributes = kernel.SetFileAttributesW
    set_attributes.argtypes = (wintypes.LPCWSTR, wintypes.DWORD)
    set_attributes.restype = wintypes.BOOL
    attrs = get_attributes(str(path))
    if attrs == _INVALID or attrs & (_REPARSE | _HIDDEN):
        return
    # Keep all existing flags; NORMAL is meaningful only by itself.
    set_attributes(str(path), (attrs & ~_NORMAL) | _HIDDEN)


def maintain_staging(path: Path, *, remove_empty: bool = False) -> None:
    """Hide ordinary reserved directories; never inspect or remove their contents."""
    path = Path(path)
    with _GUARD:
        if not _ordinary_staging(path):
            return
        with suppress(OSError):
            _hide_windows_directory(path)
        if remove_empty and not _ACTIVE.get(path):
            # rmdir is the emptiness check and deletion in one operation. An existing
            # SQLite DB, journal, selection, recovery file or lease makes this fail.
            with suppress(OSError):
                path.rmdir()


class StagingUse:
    """Keep staging available while preparing/writing a transfer or new state DB."""
    def __init__(self, path: Path):
        self.path = Path(path)
        self.marker: Path | None = None
        self.managed = self.path.is_absolute() and self.path.name == STAGING_NAME
        self.entered = False

    def __enter__(self):
        self.path.mkdir(parents=True, exist_ok=True)
        if not self.managed:
            return self
        with _GUARD:
            if not _ordinary_staging(self.path) and not self.path.exists():
                with suppress(OSError):
                    self.path.mkdir(exist_ok=True)
            if not _ordinary_staging(self.path):
                return self
            _ACTIVE[self.path] = _ACTIVE.get(self.path, 0) + 1
            self.entered = True
            maintain_staging(self.path)
            # The transient marker also protects an empty directory from another
            # application instance. A crash leaves it in place (never sweep it).
            try:
                fd, marker = tempfile.mkstemp(prefix='.active-', suffix='.lease', dir=self.path)
            except FileNotFoundError:
                # Another idle instance may have removed an empty directory
                # immediately before this lease. Recreate only this exact child.
                with suppress(OSError):
                    self.path.mkdir(exist_ok=True)
                    if _ordinary_staging(self.path):
                        maintain_staging(self.path)
                        fd, marker = tempfile.mkstemp(prefix='.active-', suffix='.lease', dir=self.path)
                        self.marker = Path(marker)
                        os.close(fd)
            except OSError:
                pass  # Some synchronized folders reject housekeeping files.
            else:
                self.marker = Path(marker)
                with suppress(OSError):
                    os.close(fd)
        return self

    def __exit__(self, *_):
        if not self.entered:
            return
        self.entered = False
        with _GUARD:
            if self.marker is not None and _ordinary_staging(self.path):
                with suppress(OSError):
                    self.marker.unlink()
            n = _ACTIVE[self.path] - 1
            if n:
                _ACTIVE[self.path] = n
            else:
                del _ACTIVE[self.path]
            maintain_staging(self.path, remove_empty=True)
