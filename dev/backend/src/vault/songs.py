"""Songs as the pages show them, from a list of ids."""

from __future__ import annotations

import sqlite3

COUNTED = "(p.is_complete = 1 OR p.is_complete IS NULL)"


def details(conn: sqlite3.Connection, ids: list[str]) -> list[dict]:
    """These songs, in this order, with their love and plays."""
    found: dict[str, dict] = {}
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        for r in conn.execute(
                f"""SELECT t.track_id, t.artist, t.title, t.spotify_uri, t.youtube_video_id, t.search_fallback,
                           COALESCE(l.is_loved, 0) AS loved,
                           (SELECT json_group_array(ta.artist) FROM track_artists ta WHERE ta.track_id = t.track_id) AS featured_json,
                           (SELECT COUNT(*) FROM plays p WHERE p.track_id = t.track_id AND {COUNTED}) AS plays
                    FROM tracks t LEFT JOIN track_love l USING (track_id)
                    WHERE t.track_id IN ({','.join('?' * len(part))})""", part):
            found[r["track_id"]] = dict(r)
    return [found[t] for t in ids if t in found]
