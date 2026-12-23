"""SQLite connection and migrations."""

from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

# The dev/ folder. The app/ folder has its own database: its vault.cmd sets VAULT_DB and VAULT_WEB.
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "vault.db"


def db_path() -> Path:
    return Path(os.environ.get("VAULT_DB", DEFAULT_DB_PATH))


def new_id() -> str:
    return str(uuid.uuid4())


def utc_now() -> str:
    return to_iso(datetime.now(UTC))


def to_iso(dt: datetime) -> str:
    """Store timestamps as 'YYYY-MM-DDTHH:MM:SSZ' (UTC, second precision)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)   # Python 3.11+ reads the trailing Z


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(path) if path else db_path()
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    migrate(conn)
    return conn


def _migrations() -> list[tuple[int, str]]:
    files = resources.files("vault.migrations")
    out = []
    for f in files.iterdir():
        name = f.name
        if name.endswith(".sql") and name[:4].isdigit():
            out.append((int(name[:4]), f.read_text(encoding="utf-8")))
    return sorted(out)


def latest_version() -> int:
    return _migrations()[-1][0]


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations. Returns the current schema version. An existing database is backed
    up first; if that fails, it isn't touched."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    file = conn.execute("PRAGMA database_list").fetchone()[2]
    if file and 0 < version < latest_version():
        from . import backup
        backup.create("upgrade", Path(file))
    for number, sql in _migrations():
        if number > version:
            conn.executescript("BEGIN;" + sql + f";PRAGMA user_version={number};COMMIT;")
            version = number
    return version


def get_setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()
