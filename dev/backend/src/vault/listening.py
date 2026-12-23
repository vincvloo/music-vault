"""Listening time for YouTube plays, which Google exports without any duration.

1. Video lengths come from the official YouTube Data API (videos.list, 50 videos per call,
   1 quota unit per call; the free quota is 10,000 units a day). The user's own API key is kept
   in the vault's settings or in the VAULT_YOUTUBE_API_KEY environment variable.
2. Each play's listened time is estimated as the video length, cut short when the next thing
   started earlier (another video, a Spotify song, or a non-music video): starting the next one
   40 s later means 40 s were listened. Without a known length, a typical song length is used.

Estimates are stored in plays.ms_estimated and always shown apart from real Spotify times.

The same call also returns YouTube's category for each video (10 = Music), used to sort the
videos that weren't recognised as music (see pipeline.sort_by_category), and the description,
where YouTube Music tracks ("Provided to YouTube by ...") give their release date.
"""

from __future__ import annotations

import bisect
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx

from . import db

API_URL = "https://www.googleapis.com/youtube/v3/videos"
BATCH = 50
DEFAULT_MS = 210_000            # typical song length when the video length is unknown
VIDEO_ID = re.compile(r"[?&]v=([\w-]{11})")
ISO_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
KEY_SETTING = "youtube_api_key"
KEY_FORMAT = re.compile(r"[A-Za-z0-9_-]{20,80}")
YOUTUBE_SOURCES = ("youtube_takeout", "youtube_portability")


def api_key(conn: sqlite3.Connection) -> str | None:
    return os.environ.get("VAULT_YOUTUBE_API_KEY") or db.get_setting(conn, KEY_SETTING) or None


def parse_iso_duration(text: str) -> int | None:
    """'PT4M13S' -> 253000 ms. 'P0D' (live streams) -> None."""
    m = ISO_DURATION.match(text or "")
    if not m:
        return None
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    ms = (((d * 24 + h) * 60 + mi) * 60 + s) * 1000
    return ms or None


def candidate_videos(conn: sqlite3.Connection) -> set[str]:
    """Videos set aside as maybe not music, waiting in Review."""
    q = ",".join("?" * len(YOUTUBE_SOURCES))
    out = set()
    for (url,) in conn.execute(
            f"SELECT json_extract(payload_json, '$.titleUrl') FROM staging_raw "
            f"WHERE processing_status = 'non_music_candidate' AND source_type IN ({q})", YOUTUBE_SOURCES):
        m = VIDEO_ID.search(url or "")
        if m:
            out.add(m.group(1))
    return out


def videos_to_fetch(conn: sqlite3.Connection) -> list[str]:
    """Videos of your plays and of Review not looked up yet (or looked up before categories)."""
    done = {r[0] for r in conn.execute("SELECT video_id FROM video_durations WHERE has_category = 1 AND has_release = 1")}
    return sorted((set(play_videos(conn).values()) | candidate_videos(conn)) - done)


def play_videos(conn: sqlite3.Connection) -> dict[str, str]:
    """{play_id: video_id} for plays that came from YouTube."""
    q = ",".join("?" * len(YOUTUBE_SOURCES))
    out = {}
    for play_id, url in conn.execute(
            f"SELECT play_id, json_extract(payload_json, '$.titleUrl') FROM staging_raw "
            f"WHERE play_id IS NOT NULL AND source_type IN ({q})", YOUTUBE_SOURCES):
        m = VIDEO_ID.search(url or "")
        if m:
            out[play_id] = m.group(1)
    return out


@dataclass
class FetchReport:
    requested: int = 0
    fetched: int = 0
    unavailable: int = 0
    calls: int = 0
    error: str | None = None


class ApiKeyError(ValueError):
    pass


def fetch_durations(conn: sqlite3.Connection, key: str, client: httpx.Client | None = None) -> FetchReport:
    """Fetch lengths and categories of the videos not looked up yet. Stops cleanly on a bad key
    or an exhausted quota, keeping what was fetched; running it again continues where it stopped."""
    todo = videos_to_fetch(conn)
    rep = FetchReport(requested=len(todo))
    own = client is None
    client = client or httpx.Client(timeout=20)
    try:
        for i in range(0, len(todo), BATCH):
            batch = todo[i:i + BATCH]
            resp = client.get(API_URL, params={
                "part": "contentDetails,snippet", "id": ",".join(batch), "key": key, "maxResults": BATCH,
                "fields": "items(id,contentDetails/duration,snippet/categoryId,snippet/description)"})
            rep.calls += 1
            if resp.status_code != 200:
                rep.error = _api_error(resp)
                break
            items = resp.json().get("items", [])
            found = {item["id"]: parse_iso_duration(item.get("contentDetails", {}).get("duration", ""))
                     for item in items}
            category = {item["id"]: _int(item.get("snippet", {}).get("categoryId")) for item in items}
            released = {item["id"]: released_year(item.get("snippet", {}).get("description", "")) for item in items}
            now = db.utc_now()
            conn.executemany(
                "INSERT OR REPLACE INTO video_durations(video_id, duration_ms, fetched_at_utc, category_id, has_category, "
                "released_year, has_release) VALUES (?, ?, ?, ?, 1, ?, 1)",
                [(vid, found.get(vid), now, category.get(vid), released.get(vid)) for vid in batch])
            conn.commit()
            rep.fetched += sum(1 for v in batch if found.get(v))
            rep.unavailable += sum(1 for v in batch if not found.get(v))
    except httpx.HTTPError as e:
        rep.error = f"Couldn't reach YouTube: {e.__class__.__name__}"
    finally:
        if own:
            client.close()
    return rep


RELEASED_ON = re.compile(r"^Released on: (\d{4})-\d{2}-\d{2}", re.MULTILINE)
PHONOGRAM = re.compile(r"^℗ (\d{4})\b", re.MULTILINE)


def released_year(description: str) -> int | None:
    """Release year of a YouTube Music track, from its auto-generated description. Other
    videos only have an upload date, which says nothing about when the song came out."""
    if not (description or "").startswith("Provided to YouTube by"):
        return None
    m = RELEASED_ON.search(description) or PHONOGRAM.search(description)
    year = int(m.group(1)) if m else None
    return year if year and 1900 <= year <= datetime.now(UTC).year + 1 else None


def apply_release_years(conn: sqlite3.Connection) -> int:
    """Fill unknown release years from the YouTube Music tracks you played (earliest one)."""
    years: dict[str, int] = {}
    video_year = {v: y for v, y in conn.execute(
        "SELECT video_id, released_year FROM video_durations WHERE released_year IS NOT NULL")}
    play_track = dict(conn.execute("SELECT play_id, track_id FROM plays"))
    for play_id, vid in play_videos(conn).items():
        if (y := video_year.get(vid)) and (t := play_track.get(play_id)):
            years[t] = min(y, years.get(t, y))
    n = 0
    for track_id, year in years.items():
        n += conn.execute("UPDATE tracks SET release_year = ?, release_year_source = 'youtube' "
                          "WHERE track_id = ? AND release_year IS NULL", (year, track_id)).rowcount
    conn.commit()
    return n


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _api_error(resp: httpx.Response) -> str:
    try:
        err = resp.json()["error"]
        reason = (err.get("errors") or [{}])[0].get("reason", "")
        message = err.get("message", "")
    except (ValueError, KeyError, TypeError):
        reason, message = "", resp.text[:200]
    if reason in ("quotaExceeded", "dailyLimitExceeded"):
        return "Daily YouTube quota used up. What was fetched is kept: try again tomorrow to continue."
    if reason == "keyInvalid" or "api key not valid" in message.lower():
        return "YouTube refused the API key. Check it was copied whole."
    if reason == "accessNotConfigured" or "has not been used" in message or "disabled" in message:
        return "The YouTube Data API v3 isn't enabled for this key's Google Cloud project."
    return f"YouTube API error {resp.status_code}: {message or reason}"


def estimate(conn: sqlite3.Connection) -> int:
    """Recompute ms_estimated for every play without a real duration. Returns how many."""
    starts: list[float] = []
    for (t,) in conn.execute("SELECT played_at_utc FROM plays"):
        starts.append(db.from_iso(t).timestamp())
    q = ",".join("?" * len(YOUTUBE_SOURCES))
    for (t,) in conn.execute(   # non-music videos (set aside or ignored) also end the song before them
            f"SELECT json_extract(payload_json, '$.time') FROM staging_raw "
            f"WHERE processing_status IN ('non_music_candidate', 'ignored_channel', 'ignored_category', 'ignored') "
            f"AND source_type IN ({q})", YOUTUBE_SOURCES):
        if t:
            starts.append(db.from_iso(t).timestamp())
    starts.sort()

    lengths = {vid: ms for vid, ms in conn.execute(
        "SELECT video_id, duration_ms FROM video_durations WHERE duration_ms IS NOT NULL")}
    videos = play_videos(conn)
    updates = []
    for play_id, t, track_ms in conn.execute(
            """SELECT p.play_id, p.played_at_utc, t.duration_ms FROM plays p JOIN tracks t USING (track_id)
               WHERE p.ms_played IS NULL""").fetchall():
        start = db.from_iso(t).timestamp()
        length = lengths.get(videos.get(play_id, "")) or track_ms or DEFAULT_MS
        i = bisect.bisect_right(starts, start)
        if i < len(starts):
            length = min(length, int((starts[i] - start) * 1000))
        updates.append((length, play_id))
    conn.executemany("UPDATE plays SET ms_estimated = ? WHERE play_id = ?", updates)
    conn.commit()
    return len(updates)


def status(conn: sqlite3.Connection) -> dict:
    videos = set(play_videos(conn).values())
    known = {vid: ms for vid, ms in conn.execute("SELECT video_id, duration_ms FROM video_durations")}
    with_len = sum(1 for v in videos if known.get(v))
    looked_up = sum(1 for v in videos if v in known)
    est = conn.execute("SELECT COUNT(*), COALESCE(SUM(ms_estimated), 0) FROM plays "
                       "WHERE ms_played IS NULL AND ms_estimated IS NOT NULL").fetchone()
    return {
        "key_set": bool(api_key(conn)),
        "key_from_env": bool(os.environ.get("VAULT_YOUTUBE_API_KEY")),
        "videos": len(videos),
        "videos_with_length": with_len,
        "videos_unavailable": looked_up - with_len,
        "videos_to_fetch": len(videos_to_fetch(conn)),
        "plays_estimated": est[0],
        "hours_estimated": round(est[1] / 3_600_000, 1),
    }
