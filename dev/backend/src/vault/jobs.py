"""Long lookups that carry on by themselves: MusicBrainz always (until you press Stop), the Gemini jobs
once you have started them. They restart with the vault, and when new songs bring more to look up."""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import closing

from . import ai_languages, ai_styles, db, enrich

HOUR = 3600.0
# name: (module, on before you ever touched it, wait between two starts: Gemini's free quota resets daily)
JOBS = {
    "musicbrainz": (enrich, True, HOUR),
    "gemini_styles": (ai_styles, False, 6 * HOUR),
    "gemini_languages": (ai_languages, False, 6 * HOUR),
}
_last_start: dict[str, float] = {}


def wanted(conn: sqlite3.Connection, name: str) -> bool:
    value = db.get_setting(conn, f"keep_{name}")
    return JOBS[name][1] if value is None else value == "1"


def start(conn: sqlite3.Connection, name: str) -> None:
    """You pressed Start: run it, and carry on after a restart."""
    db.set_setting(conn, f"keep_{name}", "1")
    _last_start[name] = time.monotonic()
    JOBS[name][0].start_job()


def stop(conn: sqlite3.Connection, name: str) -> None:
    """You pressed Stop: it stays stopped until you start it again."""
    db.set_setting(conn, f"keep_{name}", "0")
    JOBS[name][0].stop_job()


def _has_work(conn: sqlite3.Connection, name: str) -> bool:
    if name == "musicbrainz":
        return bool(enrich.artists_to_look_up(conn) or enrich.songs_to_check(conn))
    if not ai_styles.api_key(conn):
        return False
    return bool(ai_styles.to_ask(conn) if name == "gemini_styles" else ai_languages.to_detect(conn))


def tick(conn: sqlite3.Connection) -> list[str]:
    """Start what should be running and isn't. Returns what was started."""
    started = []
    for name, (module, _, wait) in JOBS.items():
        last = _last_start.get(name)
        if module._job.running or not wanted(conn, name) or (last is not None and time.monotonic() - last < wait):
            continue
        if _has_work(conn, name):
            _last_start[name] = time.monotonic()
            module.start_job()
            started.append(name)
    return started


def scheduler(stop_event: threading.Event, every_seconds: int = 600, first_delay: int = 45) -> None:
    while not stop_event.wait(first_delay):
        first_delay = every_seconds
        try:
            with closing(db.connect()) as conn:
                tick(conn)
        except Exception:  # noqa: BLE001, S110 - a scheduler tick must never kill the server
            pass
