from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path



@dataclass(frozen=True)
class HistoryRecord:
    remote_path: str
    remote_size: int
    remote_modified: str | None
    sha256: str
    destination: str
    state: str


class TransferHistory:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS transfers (
          remote_path TEXT NOT NULL, remote_size INTEGER NOT NULL, remote_modified TEXT,
          sha256 TEXT, destination TEXT, state TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
          PRIMARY KEY(remote_path, remote_size, remote_modified))""")
        self.db.commit()

    def completed(self, remote_path: str, size: int, modified: str | None) -> HistoryRecord | None:
        row = self.db.execute("SELECT remote_path,remote_size,remote_modified,sha256,destination,state FROM transfers WHERE remote_path=? AND remote_size=? AND remote_modified IS ? AND state='completed'", (remote_path, size, modified)).fetchone()
        return HistoryRecord(*row) if row else None

    def record(self, record: HistoryRecord) -> None:
        self.db.execute("INSERT OR REPLACE INTO transfers(remote_path,remote_size,remote_modified,sha256,destination,state,updated_at) VALUES (?,?,?,?,?,?,CURRENT_TIMESTAMP)", (record.remote_path, record.remote_size, record.remote_modified, record.sha256, record.destination, record.state))
        self.db.commit()

    def close(self) -> None:
        self.db.close()


def legacy_completed(path: Path, remote_path: str, size: int, modified: str | None):
    """Opening old histories for migration never creates or updates them."""
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            row = db.execute(
                "SELECT remote_path,remote_size,remote_modified,sha256,destination,state FROM transfers "
                "WHERE remote_path=? AND remote_size=? AND remote_modified IS ? AND state='completed'",
                (remote_path, size, modified)).fetchone()
            return HistoryRecord(*row) if row else None
    except (OSError, sqlite3.Error):
        return None


class SuccessfulTransfers:
    """Per-user ledger, outside the destination and keyed by observed file bytes."""
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS successes (
            source TEXT NOT NULL, remote_path TEXT NOT NULL, remote_size INTEGER NOT NULL,
            remote_modified TEXT, sha256 TEXT NOT NULL, destination TEXT NOT NULL,
            PRIMARY KEY(source,remote_path,sha256))""")
        self.db.commit()

    def contains(self, source, remote_path, sha256):
        return self.db.execute("SELECT 1 FROM successes WHERE source=? AND remote_path=? AND sha256=?",
                               (source, remote_path, sha256)).fetchone() is not None

    def record(self, source, record: HistoryRecord):
        if record.state != 'completed':
            raise ValueError('Only completed transfers may enter the successful-transfer ledger')
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO successes VALUES (?,?,?,?,?,?)",
                            (source, record.remote_path, record.remote_size, record.remote_modified,
                             record.sha256, record.destination))

    def close(self):
        self.db.close()
