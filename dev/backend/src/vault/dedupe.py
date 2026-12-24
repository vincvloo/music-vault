"""Cross-source duplicate detection for plays. See docs/ingestion-and-matching.md."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from rapidfuzz import fuzz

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
    conn: sqlite3.Connection, track_id: str, platform: str, played_at_utc: str, precision: str,
    source_type: str | None = None, span_ms: int | None = None,
) -> sqlite3.Row | None:
    found = _nearest(conn, track_id, platform, played_at_utc, precision)
    if found is None and platform == "spotify" and source_type and span_ms:
        found = _listenbrainz_pair(conn, track_id, played_at_utc, source_type, span_ms)
    return found


SAME_TITLE = 92
OTHER_EXPORT = {"spotify_extended": "spotify_account_data", "spotify_account_data": "spotify_extended"}


def export_twin(conn: sqlite3.Connection, source_type: str, played_at_utc: str, ms: int | None,
                canonical_key: str) -> sqlite3.Row | None:
    """The same play in Spotify's other export: same title (or a letter apart: the
    vault may spell it its own way) and the very same milliseconds played.
    The exports may credit another artist (the song's or the album's), and a play that came through
    ListenBrainz first may be dated at its end instead of its start."""
    other = OTHER_EXPORT.get(source_type)
    if not other or not ms:
        return None
    t = db.from_iso(played_at_utc)
    span = timedelta(milliseconds=ms) + WINDOW_MINUTE
    title = canonical_key.split("::", 1)[1]
    rows = [r for r in conn.execute(
        """SELECT p.*, t.canonical_key FROM plays p JOIN tracks t USING (track_id)
           WHERE p.platform = 'spotify' AND p.source_type = ? AND p.ms_played = ? AND p.played_at_utc BETWEEN ? AND ?""",
        (other, ms, db.to_iso(t - span), db.to_iso(t + span)))
        if fuzz.ratio(r["canonical_key"].split("::", 1)[1], title) >= SAME_TITLE]
    return min(rows, key=lambda r: abs(db.from_iso(r["played_at_utc"]) - t), default=None)


def _listenbrainz_pair(conn, track_id: str, played_at_utc: str, source_type: str, span_ms: int) -> sqlite3.Row | None:
    """ListenBrainz may date a Spotify play at its start or its end, while Spotify's exports give
    the end and how long it played. So a ListenBrainz play and an export play of the same track
    are the same play when they are at most one song apart. Each ListenBrainz play pairs with
    one export play only (once merged it takes the export's source), so a song played twice in
    a row stays two plays."""
    lb_new = source_type == "listenbrainz"
    t = db.from_iso(played_at_utc)
    span = timedelta(milliseconds=span_ms) + WINDOW_SECOND
    rows = conn.execute(
        f"""SELECT * FROM plays WHERE track_id = ? AND platform = 'spotify' AND played_at_utc BETWEEN ? AND ?
              AND source_type {"!=" if lb_new else "="} 'listenbrainz'""",
        (track_id, db.to_iso(t - span), db.to_iso(t + span))).fetchall()
    return min(rows, key=lambda r: abs(db.from_iso(r["played_at_utc"]) - t), default=None)


def _nearest(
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
