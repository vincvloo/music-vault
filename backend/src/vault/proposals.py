"""Love proposals: repetition proposes, you decide. See docs/metrics-and-dashboard.md."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from . import db

COUNTED = "(p.is_complete = 1 OR p.is_complete IS NULL)"


def refresh(conn: sqlite3.Connection) -> int:
    """Wake expired snoozes and add new pending proposals. Returns how many were added."""
    now = db.utc_now()
    min_plays = int(db.get_setting(conn, "proposal_min_plays", "8"))
    min_months = int(db.get_setting(conn, "proposal_min_months", "2"))
    conn.execute(
        """UPDATE love_proposals SET status = 'pending', snoozed_until_utc = NULL
           WHERE status = 'snoozed' AND snoozed_until_utc <= ?""", (now,))
    cur = conn.execute(
        f"""INSERT INTO love_proposals(track_id, status, reason, proposed_at_utc)
            SELECT p.track_id, 'pending',
                   COUNT(*) || ' plays across ' || COUNT(DISTINCT substr(p.played_at_utc, 1, 7)) || ' months',
                   ?
            FROM plays p
            WHERE {COUNTED}
              AND p.track_id NOT IN (SELECT track_id FROM track_love WHERE is_loved = 1)
              AND p.track_id NOT IN (SELECT track_id FROM love_proposals)
            GROUP BY p.track_id
            HAVING COUNT(*) >= ? AND COUNT(DISTINCT substr(p.played_at_utc, 1, 7)) >= ?""",
        (now, min_plays, min_months),
    )
    conn.commit()
    return cur.rowcount


def decide(conn: sqlite3.Connection, track_id: str, action: str) -> None:
    """action: accept | snooze | stats_only | undo | reset"""
    now = db.utc_now()
    if action == "accept":
        conn.execute(
            """INSERT INTO track_love(track_id, is_loved, loved_at_utc, source_of_love)
               VALUES (?, 1, ?, 'recurrence_proposed')
               ON CONFLICT(track_id) DO UPDATE SET is_loved = 1""", (track_id, now))
        conn.execute("UPDATE love_proposals SET status = 'accepted', decided_at_utc = ? WHERE track_id = ?",
                     (now, track_id))
    elif action == "snooze":
        days = int(db.get_setting(conn, "snooze_days", "30"))
        until = db.to_iso(db.from_iso(now) + timedelta(days=days))
        conn.execute("""UPDATE love_proposals SET status = 'snoozed', snoozed_until_utc = ?,
                          decided_at_utc = ? WHERE track_id = ?""", (until, now, track_id))
    elif action == "stats_only":
        conn.execute("""UPDATE love_proposals SET status = 'stats_only', decided_at_utc = ?
                        WHERE track_id = ?""", (now, track_id))
    elif action == "undo":   # back to waiting, as if never decided (an accept also takes the love back)
        row = conn.execute("SELECT status FROM love_proposals WHERE track_id = ?", (track_id,)).fetchone()
        if row and row[0] == "accepted":
            conn.execute("DELETE FROM track_love WHERE track_id = ? AND source_of_love = 'recurrence_proposed'", (track_id,))
        conn.execute("""UPDATE love_proposals SET status = 'pending', snoozed_until_utc = NULL, decided_at_utc = NULL
                        WHERE track_id = ?""", (track_id,))
    elif action == "reset":
        conn.execute("DELETE FROM love_proposals WHERE track_id = ?", (track_id,))
    else:
        raise ValueError(action)
    conn.commit()


def set_love(conn: sqlite3.Connection, track_id: str, loved: bool) -> None:
    """Manual love / unlove from a track page."""
    now = db.utc_now()
    if loved:
        conn.execute(
            """INSERT INTO track_love(track_id, is_loved, loved_at_utc, source_of_love)
               VALUES (?, 1, ?, 'manual') ON CONFLICT(track_id) DO UPDATE SET is_loved = 1""",
            (track_id, now))
        conn.execute("UPDATE love_proposals SET status = 'accepted', decided_at_utc = ? WHERE track_id = ?",
                     (now, track_id))
    else:
        conn.execute("UPDATE track_love SET is_loved = 0 WHERE track_id = ?", (track_id,))
        # Unloving is a decision: don't propose it again.
        conn.execute(
            """INSERT INTO love_proposals(track_id, status, reason, proposed_at_utc, decided_at_utc)
               VALUES (?, 'stats_only', 'unloved manually', ?, ?)
               ON CONFLICT(track_id) DO UPDATE SET status = 'stats_only', decided_at_utc = excluded.decided_at_utc""",
            (track_id, now, now))
    conn.commit()


def pending(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    """Pending proposals; the reason is recomputed live (counts keep growing after proposal)."""
    rows = conn.execute(
        f"""SELECT lp.track_id, lp.proposed_at_utc, t.artist, t.title,
                  t.spotify_uri, t.youtube_video_id, t.search_fallback,
                  COUNT(p.play_id) AS plays,
                  COUNT(DISTINCT substr(p.played_at_utc, 1, 7)) AS months
           FROM love_proposals lp JOIN tracks t USING (track_id)
           LEFT JOIN plays p ON p.track_id = lp.track_id AND {COUNTED}
           WHERE lp.status = 'pending'
           GROUP BY lp.track_id ORDER BY plays DESC LIMIT ?""", (limit,)).fetchall()
    return [{**dict(r), "reason": f"{r['plays']} plays across {r['months']} months"} for r in rows]
