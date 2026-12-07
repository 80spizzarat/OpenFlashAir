"""Read-only Phase 1 support for a locally mounted FlashAir CONFIG file."""
from __future__ import annotations

import os
import hashlib
import re
import shutil
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path

RECOGNIZED = {
    'APPMODE': 'FlashAir wireless operating mode (firmware-specific; do not change automatically).',
    'APPSSID': 'Wireless network name (sensitive; no automatic change).',
    'APPNETWORKKEY': 'Wireless network key (sensitive; no automatic change).',
    'VERSION': 'Card firmware/configuration version reported by the card.',
    'WEBDAV': 'WebDAV service setting (firmware-specific).',
    'UPLOAD': 'Wireless upload setting (firmware-specific; semantics require card documentation).',
    'CIPATH': 'Connection-image path used by the card.',
    'TIMEZONE': 'Card time-zone setting.',
}


@dataclass(frozen=True)
class ConfigLine:
    raw: str
    key: str | None = None
    value: str | None = None


@dataclass
class ConfigDocument:
    lines: list[ConfigLine]
    encoding: str
    newline: str
    source_text: str
    source_bytes: bytes

    @classmethod
    def parse_bytes(cls, data: bytes) -> 'ConfigDocument':
        if data.startswith(b'\xef\xbb\xbf'): encoding, payload='utf-8-sig',data
        elif all(byte < 128 for byte in data): encoding, payload='ascii',data
        else: encoding, payload='utf-8',data
        try: text=payload.decode(encoding)
        except UnicodeDecodeError as exc: raise ValueError('CONFIG is neither ASCII nor UTF-8; preserve it without editing') from exc
        newline='\r\n' if '\r\n' in text else '\n'
        lines=[]
        for raw in text.splitlines():
            stripped=raw.strip()
            if not stripped or stripped.startswith(('#',';')) or '=' not in raw:
                lines.append(ConfigLine(raw)); continue
            key,value=raw.split('=',1); key=key.strip()
            lines.append(ConfigLine(raw,key,value))
        return cls(lines,encoding,newline,text,data)

    def values(self): return {line.key:line.value for line in self.lines if line.key}
    def recognized(self): return [(line.key,line.value,RECOGNIZED[line.key]) for line in self.lines if line.key in RECOGNIZED]
    def unknown(self): return [(line.key,line.value) for line in self.lines if line.key and line.key not in RECOGNIZED]
    def raw_text(self): return self.source_text

    def rendered_bytes(self, changes: dict[str,str | None]) -> bytes:
        """Replace only requested values, retaining every other source character verbatim."""
        rendered=[]; seen=set()
        for original in self.source_text.splitlines(keepends=True):
            body=original.rstrip('\r\n'); ending=original[len(body):]
            if '=' in body and not body.lstrip().startswith(('#',';')):
                before,value=body.split('=',1); key=before.strip()
                if key in changes:
                    if changes[key] is not None: rendered.append(before+'='+changes[key]+ending)
                    seen.add(key); continue
            rendered.append(original)
        if changes.keys()-seen:
            separator=self.newline if self.source_text and not self.source_text.endswith(('\n','\r')) else ''
            rendered.append(separator+self.newline.join(f'{key}={changes[key]}' for key in changes.keys()-seen if changes[key] is not None)+self.newline)
        return ''.join(rendered).encode(self.encoding)

    def connection_mode(self):
        values=self.values(); mode=values.get('APPMODE')
        if mode == '4':
            return 'AP mode: APPSSID/APPNETWORKKEY are the FlashAir access-point credentials (WPA2-AES).'
        if mode == '5':
            return 'Station mode: APPSSID/APPNETWORKKEY are upstream Wi-Fi credentials. APPNAME is also essential to identify the card; saving is not safe until that scope is addressed.'
        if mode == '6':
            return 'Internet pass-through: APPSSID/APPNETWORKKEY are FlashAir AP credentials; BRGSSID/BRGNETWORKKEY configure the upstream network. Saving only these fields is unsafe.'
        return f'APPMODE={mode or "missing"} is not supported for connection editing; remain read-only.'


class ConfigEditor:
    """Phase 1 reader. Physical-card writes are intentionally disabled."""
    def __init__(self,mount): self.path=self.resolve_path(mount); self.mount=self.path.parent.parent
    @staticmethod
    def resolve_path(selection) -> Path:
        """Accept a card root, its SD_WLAN directory, or the CONFIG file itself."""
        path=Path(selection)
        if path.name.upper() == 'CONFIG': return path
        if path.name.upper() == 'SD_WLAN': return path/'CONFIG'
        return path/'SD_WLAN'/'CONFIG'
    def read_bytes(self): return self.path.read_bytes()
    def inspect(self): return ConfigDocument.parse_bytes(self.read_bytes())
    @staticmethod
    def detect_cards():
        candidates=[]
        for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
            root=Path(f'{letter}:\\')
            config=ConfigEditor.resolve_path(root)
            try:
                if config.is_file(): candidates.append(config)
            except OSError: pass
        return candidates
    @staticmethod
    def safe_save_plan():
        return ('Later save phase: re-read and hash CONFIG and record file attributes; create timestamped byte-for-byte backup; '
                'write a same-volume temporary file; read it back and hash-verify; atomically replace only after '
                'a final source hash check; restore hidden/system attributes; then read and hash-verify CONFIG. On any failure retain backup and temp.')
    def save(self,*_args,**_kwargs):
        raise PermissionError('Use save_connection_settings with explicit UI confirmation.')

    @staticmethod
    def _validate_connection(mode: str, ssid: str, password: str, document: ConfigDocument, appname: str | None = None):
        if mode not in {'4','5'}: raise ValueError('Connection Mode must be Direct Connection or Client Mode.')
        if not (1 <= len(ssid) <= 32) or any(ord(char) < 32 or ord(char) > 126 for char in ssid):
            raise ValueError('Wi-Fi network name must be 1–32 printable ASCII characters.')
        if password and (not 8 <= len(password) <= 63 or any(ord(char) < 32 or ord(char) > 126 for char in password)):
            raise ValueError('Wi-Fi password must be 8–63 printable ASCII characters, or blank only if security is intentionally disabled.')
        if mode == '5':
            name=appname or document.values().get('APPNAME','')
            if not name:
                raise ValueError('Client Mode needs a FlashAir name (APPNAME). Enter the card name previously used on this network before saving.')
            if not (1 <= len(name) <= 15) or any(ord(char) < 33 or ord(char) > 126 for char in name):
                raise ValueError('FlashAir name must be 1–15 visible ASCII characters.')

    @staticmethod
    def has_connection_changes(original: dict[str,str], mode: str, ssid: str, password: str) -> bool:
        """Dialog-safe dirty check; a masked card key is unchanged until replaced by the user."""
        original_password=original.get('APPNETWORKKEY','')
        password_changed = password != original_password
        return (mode != original.get('APPMODE','') or ssid != original.get('APPSSID','') or password_changed)

    @staticmethod
    def _attributes(path: Path):
        if os.name != 'nt': return None
        import ctypes
        value=ctypes.windll.kernel32.GetFileAttributesW(str(path))
        if value == 0xFFFFFFFF: raise OSError('Unable to read CONFIG attributes')
        return value
    @staticmethod
    def _set_attributes(path: Path, value):
        if value is not None:
            import ctypes
            if not ctypes.windll.kernel32.SetFileAttributesW(str(path),value): raise OSError('Unable to restore CONFIG attributes')

    def save_connection_settings(self, mode: str, ssid: str, password: str | None, backup_dir: Path | None = None, appname: str | None = None):
        """Local mounted-card transaction. Call only after the UI confirmation prompt."""
        original=self.read_bytes(); original_hash=hashlib.sha256(original).hexdigest(); document=ConfigDocument.parse_bytes(original)
        effective_password=document.values().get('APPNETWORKKEY','') if password is None else password
        self._validate_connection(mode,ssid,effective_password,document,appname)
        changes={'APPMODE':mode,'APPSSID':ssid}
        if password is not None: changes['APPNETWORKKEY']=password
        # Owner-confirmed W-04 hotspot compatibility: an AP transaction may
        # explicitly remove the Client Mode NetBIOS/Bonjour identifier.
        if appname is not None: changes['APPNAME']=appname or None
        replacement=document.rendered_bytes(changes)
        if replacement == original: return {'changed':False,'backup':None,'path':self.path}
        # A second read prevents overwriting a card changed since the dialog was loaded.
        if hashlib.sha256(self.read_bytes()).hexdigest() != original_hash: raise RuntimeError('CONFIG changed externally; reload before saving.')
        backup_root=Path(backup_dir) if backup_dir else Path.home()/'Documents'/'OpenFlashAir'/'CONFIG-backups'
        backup_root.mkdir(parents=True,exist_ok=True); stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        backup=backup_root/f'CONFIG_{stamp}_{original_hash[:12]}.bak'; backup.write_bytes(original)
        if backup.read_bytes()!=original: raise IOError('Backup verification failed; CONFIG was not modified.')
        attributes=self._attributes(self.path); temporary=self.path.with_name(f'.CONFIG.openflashair.{stamp}.tmp')
        try:
            with temporary.open('xb') as handle: handle.write(replacement); handle.flush(); os.fsync(handle.fileno())
            if temporary.read_bytes()!=replacement: raise IOError('Staged CONFIG verification failed.')
            if hashlib.sha256(self.read_bytes()).hexdigest() != original_hash: raise RuntimeError('CONFIG changed externally; staged file retained for recovery.')
            if attributes is not None and attributes & 1: self._set_attributes(self.path,attributes & ~1)
            os.replace(temporary,self.path)
            self._set_attributes(self.path,attributes)
            if self.read_bytes()!=replacement: raise IOError('Final CONFIG verification failed; inspect backup before retrying.')
            if self._attributes(self.path)!=attributes: raise IOError('CONFIG attributes could not be verified after save.')
            return {'changed':True,'backup':backup,'path':self.path}
        except Exception:
            # Preserve backup and any surviving staged replacement as recovery evidence.
            if attributes is not None and self.path.exists():
                try: self._set_attributes(self.path,attributes)
                except OSError: pass
            raise
