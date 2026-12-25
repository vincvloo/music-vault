"""Results kept in memory, so pages that read your whole history open at once.

A result is kept until you change something in the app, a play arrives, the day changes, or ten minutes
pass: the lookups running in the background fill in styles all the time, and those can wait that long.
When several pages ask for the same thing together, it is worked out once. Kept values are shared:
never change one.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import date

KEEP_SECONDS = 600
MOST = 200
_kept: dict[tuple, tuple[tuple, float, object]] = {}      # key -> (state of the vault, when, value)
_working: dict[tuple, threading.Lock] = {}
_lock = threading.Lock()
_changes = 0


def changed() -> None:
    """You changed something: nothing kept can be trusted."""
    global _changes
    with _lock:
        _changes += 1
        for key in [k for k, (state, *_) in _kept.items() if state[0] is not None]:
            del _kept[key]


def _get(key: tuple, state: tuple):
    found = _kept.get(key)
    return found if found and found[0] == state and time.monotonic() - found[1] < KEEP_SECONDS else None


def cached[T](conn: sqlite3.Connection, key: tuple, work: Callable[[], T], *, through_changes: bool = False) -> T:
    """through_changes: your edits don't make it out of date (new plays, the day and the ten minutes still do)."""
    if conn.total_changes:            # this connection is writing: it must see its own changes
        return work()
    key = (conn.execute("PRAGMA database_list").fetchone()[2], *key)
    state = (None if through_changes else _changes, date.today(), *conn.execute("SELECT COUNT(*), MAX(rowid) FROM plays").fetchone())
    if found := _get(key, state):
        return found[2]
    with _lock:
        mine = _working.setdefault(key, threading.Lock())
    with mine:
        if found := _get(key, state):
            return found[2]
        value = work()
        with _lock:
            if through_changes or state[0] == _changes:
                while len(_kept) >= MOST:
                    _kept.pop(next(iter(_kept)))
                _kept[key] = (state, time.monotonic(), value)
        return value
