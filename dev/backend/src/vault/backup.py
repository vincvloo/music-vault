"""Backups of the vault database: one a day while the vault runs, one before each upgrade of the
database and before each restore, and whenever you ask.

A backup is a consistent snapshot (SQLite's own backup, safe while the vault is in use), checked,
then compressed into `backups/` next to the database. Old daily ones are thinned out; the ones you
made yourself are never deleted.

The same disk doesn't protect against losing the disk, so you can choose a second folder (USB drive,
synced folder). Copies there leave out your keys, tokens and PIN: a synced folder may leave the PC.
"""

from __future__ import annotations

import gzip
import os
import re
import shutil
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import ai_styles, db, google_sync, listening

COPY_SETTING = "backup_copy_folder"
SECRETS = (
    "pin_hash", "session_secret", ai_styles.KEY_SETTING, listening.KEY_SETTING,
    google_sync.K_CLIENT_ID, google_sync.K_CLIENT_SECRET, google_sync.K_REFRESH,
    google_sync.K_STATE, google_sync.K_VERIFIER, google_sync.K_JOB,
)
NAME = re.compile(r"vault-(\d{8}T\d{6}Z)-(auto|manual|upgrade|restore)\.db\.gz")
EVERY = timedelta(hours=20)      # "daily", without drifting later each day
DAYS, WEEKS, MONTHS = 7, 4, 12   # daily backups kept: one a day, then one a week, then one a month
SAFETY_KEPT = 3                  # newest kept of each of: before an upgrade, before a restore

_lock = threading.RLock()
_errors: dict[str, str | None] = {"backup": None, "copy": None}


class BackupError(RuntimeError):
    pass


def folder(database: Path | None = None) -> Path:
    return (database or db.db_path()).parent / "backups"


def copy_folder(conn: sqlite3.Connection) -> Path | None:
    value = db.get_setting(conn, COPY_SETTING)
    return Path(value) if value else None


def _taken(path: Path) -> datetime:
    return datetime.strptime(NAME.fullmatch(path.name)[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)


def _kind(path: Path) -> str:
    return NAME.fullmatch(path.name)[2]


def files(where: Path | None) -> list[Path]:
    """The backups in a folder, newest first. Anything else in it is ignored."""
    try:
        found = [p for p in where.iterdir() if NAME.fullmatch(p.name)] if where else []
    except OSError:      # not there yet, or the drive is unplugged
        return []
    return sorted(found, key=lambda p: p.name, reverse=True)


# ---------------------------------------------------------------- making one
def _check(path: Path) -> int:
    """Raise unless the file is a healthy vault database. Returns its schema version."""
    try:
        with closing(sqlite3.connect(path)) as c:
            if c.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise BackupError("This backup is damaged")
            c.execute("SELECT 1 FROM tracks LIMIT 1")
            return c.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError as e:
        raise BackupError(f"This backup can't be read: {e}") from e


def _pack(source: Path, target: Path) -> None:
    """Compress into place; the final name only ever holds a complete file."""
    part = target.with_name(target.name + ".part")
    try:
        with source.open("rb") as src, part.open("wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6) as out:
                shutil.copyfileobj(src, out, 1 << 20)
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)


def _unpack(source: Path, target: Path) -> None:
    try:
        with gzip.open(source, "rb") as src, target.open("wb") as out:
            shutil.copyfileobj(src, out, 1 << 20)
    except (EOFError, gzip.BadGzipFile) as e:
        raise BackupError("This backup is damaged") from e


def create(kind: str = "manual", database: Path | None = None) -> Path:
    """Back up the database now. Raises when it can't."""
    database = database or db.db_path()
    where = folder(database)
    with _lock:
        where.mkdir(parents=True, exist_ok=True)
        when = datetime.now(UTC)
        while (target := where / f"vault-{when:%Y%m%dT%H%M%SZ}-{kind}.db.gz").exists():
            when += timedelta(seconds=1)
        temp = where / "snapshot.tmp"
        temp.unlink(missing_ok=True)
        try:
            with closing(sqlite3.connect(database, timeout=30)) as src, closing(sqlite3.connect(temp)) as dst:
                src.backup(dst)
                dst.execute("PRAGMA journal_mode=DELETE")    # one self-contained file
            _check(temp)
            _pack(temp, target)
        finally:
            temp.unlink(missing_ok=True)
        _thin(where)
        return target


def _thin(where: Path) -> None:
    keep: set[Path] = set()
    found = files(where)
    auto = [p for p in found if _kind(p) == "auto"]
    for pattern, count in (("%Y-%m-%d", DAYS), ("%G-%V", WEEKS), ("%Y-%m", MONTHS)):
        newest: dict[str, Path] = {}
        for p in auto:
            newest.setdefault(_taken(p).strftime(pattern), p)
        keep.update(list(newest.values())[:count])
    for kind in ("upgrade", "restore"):
        keep.update([p for p in found if _kind(p) == kind][:SAFETY_KEPT])
    for p in found:
        if _kind(p) != "manual" and p not in keep:
            p.unlink(missing_ok=True)


# ---------------------------------------------------------------- the second folder
def _copy(source: Path, where: Path) -> None:
    """Copy one backup to the second folder, without keys, tokens and PIN."""
    temp = source.parent / "copy.tmp"
    temp.unlink(missing_ok=True)
    try:
        _unpack(source, temp)
        with closing(sqlite3.connect(temp)) as c:
            c.executemany("DELETE FROM settings WHERE key = ?", [(k,) for k in SECRETS])
            c.commit()
            c.execute("VACUUM")       # deleted values would otherwise stay readable in the file
        _pack(temp, where / source.name)
    finally:
        temp.unlink(missing_ok=True)


def copy_latest(conn: sqlite3.Connection) -> None:
    """Bring the newest backup to the second folder if it isn't there. A failure is shown in Settings
    and tried again later (an unplugged drive is normal)."""
    where = copy_folder(conn)
    with _lock:
        newest = next(iter(files(folder())), None)
        if where is None or newest is None:
            _errors["copy"] = None
            return
        try:
            if not where.is_dir():
                raise OSError("the folder isn't available")
            if not (where / newest.name).exists():
                _copy(newest, where)
                _thin(where)
            _errors["copy"] = None
        except (OSError, sqlite3.Error, BackupError) as e:
            _errors["copy"] = f"Couldn't copy to {where}: {e}"


def set_copy_folder(conn: sqlite3.Connection, value: str) -> None:
    value = value.strip().strip('"')
    if value:
        path = Path(value)
        if not path.is_absolute() or not path.is_dir():
            raise BackupError("That folder doesn't exist. Give its full path, e.g. E:\\Music Vault backups")
        if path.resolve() == folder().resolve():
            raise BackupError("That's already the main backup folder: choose one on another drive")
        value = str(path)
    db.set_setting(conn, COPY_SETTING, value)
    copy_latest(conn)


# ---------------------------------------------------------------- restoring
def _busy() -> str | None:
    from . import ai_languages, enrich, listenbrainz_sync
    for module, label in ((enrich, "the MusicBrainz lookup"), (ai_styles, "the Gemini styles job"),
                          (ai_languages, "the Gemini languages job"), (google_sync, "the YouTube sync"),
                          (listenbrainz_sync, "the Spotify sync")):
        if module._job.running:
            return label
    return None


def restore(name: str) -> Path:
    """Replace the vault's content with a backup's. The current content is backed up first, and the
    keys, tokens and PIN in use now are kept. Returns that safety backup."""
    if not NAME.fullmatch(name):
        raise BackupError("Not a vault backup")
    with _lock:
        if label := _busy():
            raise BackupError(f"Stop {label} first, or wait for it to finish")
        with closing(db.connect()) as conn:
            source = next((p for w in (folder(), copy_folder(conn)) for p in files(w) if p.name == name), None)
            kept = [(k, v) for k in (*SECRETS, COPY_SETTING) if (v := db.get_setting(conn, k)) is not None]
        if source is None:
            raise BackupError("That backup isn't there any more")
        temp = folder() / "restore.tmp"
        folder().mkdir(parents=True, exist_ok=True)
        try:
            _unpack(source, temp)
            if _check(temp) > db.latest_version():
                raise BackupError("This backup comes from a newer version of Music Vault: update the app first")
            safety = create("restore")
            with closing(sqlite3.connect(temp)) as src:
                src.executemany("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", kept)
                src.commit()
                with closing(sqlite3.connect(db.db_path(), timeout=30)) as live:
                    src.backup(live)      # one transaction: all of it, or nothing
        finally:
            temp.unlink(missing_ok=True)
        db.connect().close()              # upgrades an older backup to today's schema
        return safety


# ---------------------------------------------------------------- daily
def due() -> bool:
    newest = next((p for p in files(folder()) if _kind(p) == "auto"), None)
    return newest is None or datetime.now(UTC) - _taken(newest) >= EVERY


def tick() -> None:
    """Make today's backup if it's due, and bring the second folder up to date."""
    try:
        if due():
            create("auto")
        _errors["backup"] = None
    except (OSError, sqlite3.Error, BackupError) as e:
        _errors["backup"] = f"The last automatic backup failed: {e}"
    with closing(db.connect()) as conn:
        copy_latest(conn)


def scheduler(stop: threading.Event, every_seconds: int = 600, first_delay: int = 15) -> None:
    while not stop.wait(first_delay):
        first_delay = every_seconds
        try:
            tick()
        except Exception as e:  # noqa: BLE001 - a scheduler tick must never kill the server
            _errors["backup"] = f"The last automatic backup failed: {e}"


def status(conn: sqlite3.Connection) -> dict:
    second = copy_folder(conn)
    here, there = files(folder()), files(second)
    names = {p.name for p in here}
    copied = {p.name for p in there}
    rows = []
    for p in sorted(here + [q for q in there if q.name not in names], key=lambda q: q.name, reverse=True):
        try:
            size = p.stat().st_size
        except OSError:
            continue
        rows.append({"name": p.name, "kind": _kind(p), "taken_at_utc": db.to_iso(_taken(p)), "bytes": size,
                     "here": p.name in names, "copied": p.name in copied})
    return {"folder": str(folder()), "copy_folder": str(second) if second else "", "backups": rows,
            "errors": [e for e in _errors.values() if e]}
