"""Artists that may not be music: YouTube channels (sketches, science, gaming, podcasts) that got
imported as songs. Nothing here decides alone: the list gathers the signs, you answer.

Signs, per artist (a song takes its artist's styles, and channels are usually the "artist"):
  ai_not_music   Gemini said it's a channel, not music (strong)
  ai_no_style    Gemini was asked for styles and knew none
  mb_not_found   MusicBrainz doesn't know the artist
  no_language    Gemini couldn't tell the language of most of its songs
  only_youtube   every play is a plain YouTube video (none on YouTube Music or Spotify)
An artist is listed when it has no style and at least one sign, or when Gemini says not music.

"Not music" takes out its plain-YouTube plays and ignores its channels from now on, exactly like
"Not music" on a channel in Review (Ignored channels there can undo it). Plays from YouTube Music
or Spotify, love and memories stay.
"""

from __future__ import annotations

import sqlite3
from collections import Counter

from . import db, pipeline, proposals
from .normalize import artist_slug

WEIGHTS = {"ai_not_music": 3, "ai_no_style": 1, "mb_not_found": 1, "no_language": 1, "only_youtube": 1}
LABELS = {
    "ai_not_music": "Gemini: not music",
    "ai_no_style": "Gemini knows no style",
    "mb_not_found": "Not on MusicBrainz",
    "no_language": "No language found",
    "only_youtube": "Only plain YouTube",
}


def _artists(conn: sqlite3.Connection) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in conn.execute(
            """SELECT t.track_id, t.artist, t.title, t.primary_style, COALESCE(l.is_loved, 0) AS loved,
                      SUM(p.platform = 'youtube') AS yt, SUM(p.platform <> 'youtube') AS other
               FROM tracks t
               JOIN plays p USING (track_id)
               LEFT JOIN track_love l USING (track_id)
               GROUP BY t.track_id ORDER BY COUNT(*) DESC"""):
        key = artist_slug(r["artist"])
        if not key:
            continue
        a = out.setdefault(key, {"artist_key": key, "names": Counter(), "songs": 0, "styled": 0, "loved": 0,
                                 "youtube_plays": 0, "other_plays": 0, "titles": [], "track_ids": []})
        a["names"][r["artist"]] += (r["yt"] or 0) + (r["other"] or 0)
        a["songs"] += 1
        a["styled"] += r["primary_style"] is not None
        a["loved"] += r["loved"]
        a["youtube_plays"] += r["yt"] or 0
        a["other_plays"] += r["other"] or 0
        a["track_ids"].append(r["track_id"])
        if len(a["titles"]) < 3:
            a["titles"].append({"track_id": r["track_id"], "title": r["title"]})
    return out


def candidates(conn: sqlite3.Connection, limit: int = 100, offset: int = 0) -> dict:
    artists = _artists(conn)
    decided = {r[0] for r in conn.execute("SELECT artist_key FROM music_checks")}
    ai = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT artist_key, not_music, styles_json FROM ai_style_suggestions")}
    not_found = {r[0] for r in conn.execute("SELECT artist_key FROM artist_info WHERE status = 'not_found'")}
    langs: dict[str, list[int]] = {}
    for artist, unknown in conn.execute(
            "SELECT t.artist, c.language IS NULL FROM language_checks c JOIN tracks t USING (track_id)"):
        n = langs.setdefault(artist_slug(artist), [0, 0])
        n[0] += 1
        n[1] += unknown
    rows = []
    for key, a in artists.items():
        if key in decided:
            continue
        signs = []
        not_music, styles_json = ai.get(key, (0, None))
        if not_music:
            signs.append("ai_not_music")
        elif styles_json == "[]":
            signs.append("ai_no_style")
        if key in not_found:
            signs.append("mb_not_found")
        checked, unknown = langs.get(key, (0, 0))
        if checked and unknown * 2 >= checked:
            signs.append("no_language")
        if a["youtube_plays"] and not a["other_plays"]:
            signs.append("only_youtube")
        strong = "ai_not_music" in signs
        weak = [s for s in signs if s != "only_youtube"]
        if not (strong or (a["styled"] == 0 and weak)):
            continue
        a = {k: v for k, v in a.items() if k not in ("names", "track_ids")} | {"artist": a["names"].most_common(1)[0][0]}
        a["signs"] = [{"sign": s, "label": LABELS[s]} for s in signs]
        a["score"] = sum(WEIGHTS[s] for s in signs)
        rows.append(a)
    rows.sort(key=lambda a: (-a["score"], -(a["youtube_plays"] + a["other_plays"]), a["artist"].lower()))
    return {"count": len(rows), "plays": sum(a["youtube_plays"] for a in rows), "rows": rows[offset:offset + limit],
            "decided": dict(conn.execute("SELECT decision, COUNT(*) FROM music_checks GROUP BY decision").fetchall())}


def _youtube_rows(conn: sqlite3.Connection, track_ids: list[str]) -> list[tuple[str, str | None]]:
    """(staging_id, channel) of the plain-YouTube plays of these songs."""
    out = []
    for tid in track_ids:
        out += [(r[0], r[1]) for r in conn.execute(
            """SELECT s.staging_id, json_extract(s.payload_json, '$.subtitles[0].name')
               FROM plays p JOIN staging_raw s ON s.play_id = p.play_id
               WHERE p.track_id = ? AND p.platform = 'youtube'""", (tid,))]
    return out


def decide(conn: sqlite3.Connection, artist_key: str, is_music: bool) -> dict:
    """Your answer for one artist. Not music: its plain-YouTube plays come out and its channels are ignored."""
    a = _artists(conn).get(artist_key)
    if a is None:
        raise KeyError(artist_key)
    name = a["names"].most_common(1)[0][0]
    removed, channels = 0, set()
    if not is_music:
        rows = _youtube_rows(conn, a["track_ids"])
        channels = {ch for _, ch in rows if ch}
        if channels:
            pipeline._save_list(conn, "youtube_channel_blocklist", pipeline.channel_blocklist(conn) | channels)
        removed = pipeline.unimport(conn, [sid for sid, _ in rows], "ignored_channel")
        proposals.refresh(conn)
    conn.execute("""INSERT OR REPLACE INTO music_checks(artist_key, name, decision, plays_removed, decided_at_utc)
                    VALUES (?, ?, ?, ?, ?)""", (artist_key, name, "music" if is_music else "not_music", removed, db.utc_now()))
    conn.commit()
    return {"artist": name, "plays_removed": removed, "plays_kept": a["other_plays"] if not is_music else 0,
            "channels": sorted(channels)}
