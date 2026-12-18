"""Cross-source duplicate detection for plays. See docs/ingestion-and-matching.md."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from . import db

# Higher = richer record; the richer source's fields win on merge.
SOURCE_RANK = {
    "spotify_extended": 4,
    "spotify_account_data": 3,
    "youtube_portability": 3,
    "youtube_takeout": 3,
    "listenbrainz": 2,
}

WINDOW_SECOND = timedelta(seconds=90)
WINDOW_MINUTE = timedelta(minutes=2)

MERGE_FIELDS = ("ms_played", "is_complete", "skipped", "device_type", "conn_country")


def find_duplicate(
    conn: sqlite3.Connection, track_id: str, platform: str, played_at_utc: str, precision: str
) -> sqlite3.Row | None:
    window = WINDOW_MINUTE if precision == "minute" else WINDOW_SECOND
    t = db.from_iso(played_at_utc)
    lo, hi = db.to_iso(t - window), db.to_iso(t + window)
    rows = conn.execute(
        """SELECT * FROM plays WHERE track_id = ? AND platform = ?
             AND played_at_utc BETWEEN ? AND ?""",
        (track_id, platform, lo, hi),
    ).fetchall()
    if not rows:
        return None
    # Minute-precision existing plays need the wider window too.
    if precision != "minute":
        rows = [
            r for r in rows
            if r["timestamp_precision"] == "minute"
            or abs(db.from_iso(r["played_at_utc"]) - t) <= WINDOW_SECOND
        ]
    return min(rows, key=lambda r: abs(db.from_iso(r["played_at_utc"]) - t), default=None)


def merge_into(conn: sqlite3.Connection, existing: sqlite3.Row, new: dict) -> None:
    """Fill gaps on the existing play; if the new source is richer, its values win."""
    richer = SOURCE_RANK.get(new["source_type"], 0) > SOURCE_RANK.get(existing["source_type"], 0)
    updates = {}
    for field in MERGE_FIELDS:
        value = new.get(field)
        if value is None:
            continue
        if existing[field] is None or richer:
            updates[field] = value
    if richer:
        updates["source_type"] = new["source_type"]
        if new.get("timestamp_precision") == "second":
            updates["timestamp_precision"] = "second"
            updates["played_at_utc"] = new["played_at_utc"]
    if not updates:
        return
    sets = ", ".join(f"{k} = ?" for k in updates)
    try:
        conn.execute(
            f"UPDATE plays SET {sets} WHERE play_id = ?", (*updates.values(), existing["play_id"])
        )
    except sqlite3.IntegrityError:
        updates.pop("played_at_utc", None)
        sets = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE plays SET {sets} WHERE play_id = ?", (*updates.values(), existing["play_id"])
        )
