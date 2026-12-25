"""Playlists built from what you listen to: similar music, old love, songs to rediscover,
by type (main genre) and sub-type (the song's styles), and the whole library.

Everything is computed on demand from `tracks` and `plays`. A playlist is a list of songs:
the app opens it in your player (YouTube plays up to 50 videos as a temporary queue).
"""

from __future__ import annotations

import json
import random
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from . import db
from .cache import cached
from .credits import compact
from .metrics import SESSION_GAP
from .styles import style_key, tidy

OLD_LOVE_DAYS = 365        # a loved song you haven't played for a year
REDISCOVER_DAYS = 180      # a song you played a lot, silent for six months
REDISCOVER_MIN_PLAYS = 5
YOUTUBE_QUEUE = 50         # youtube.com/watch_videos takes up to 50 ids
ARTIST_CAP = 3             # songs per artist at the top of a "similar" list
SAME_ARTIST_CAP = 2

READY = {
    "old_love": ("Old love", "Songs in Love you haven't played for a year"),
    "rediscover": ("To rediscover", "Songs you played a lot, silent for six months"),
    "most_played": ("All-time most played", "Your biggest songs, ever"),
    "recent_favourites": ("On repeat lately", "Most played these last 60 days"),
    "never_loved": ("Played a lot, never loved", "Your habits: 10+ plays, not in Love"),
}


@dataclass
class Song:
    track_id: str
    artist: str
    title: str
    spotify_uri: str | None
    youtube_video_id: str | None
    search_fallback: str
    featured_json: str | None
    primary_style: str | None
    styles: list[str]
    release_year: int | None
    country: str | None
    loved: int
    plays: int = 0
    recent_plays: int = 0
    first_played: str | None = None
    last_played: str | None = None
    languages: set[str] = field(default_factory=set)

    @property
    def style_keys(self) -> set[str]:
        return {style_key(s) for s in self.styles}

    def out(self, reason: str = "") -> dict:
        return {"track_id": self.track_id, "artist": self.artist, "title": self.title,
                "spotify_uri": self.spotify_uri, "youtube_video_id": self.youtube_video_id,
                "search_fallback": self.search_fallback, "featured_json": self.featured_json,
                "primary_style": self.primary_style, "release_year": self.release_year,
                "country": self.country, "loved": self.loved, "plays": self.plays,
                "last_played": self.last_played, "reason": reason}


def _now() -> datetime:
    return datetime.now(UTC)


def _days_since(iso: str | None, now: datetime) -> float:
    return (now - db.from_iso(iso)).total_seconds() / 86400 if iso else float("inf")


def library(conn: sqlite3.Connection, now: datetime | None = None) -> dict[str, Song]:
    """Every song with its plays, love, styles and languages."""
    now = now or _now()
    recent_from = db.to_iso(now - timedelta(days=60))
    songs: dict[str, Song] = {}
    for r in conn.execute(
        """SELECT t.track_id, t.artist, t.title, t.spotify_uri, t.youtube_video_id, t.search_fallback,
                  t.primary_style, t.secondary_styles_json, t.release_year, t.country,
                  COALESCE(l.is_loved, 0) AS loved,
                  (SELECT json_group_array(ta.artist) FROM track_artists ta WHERE ta.track_id = t.track_id) AS featured_json,
                  COUNT(p.played_at_utc) AS plays, MIN(p.played_at_utc) AS first_played, MAX(p.played_at_utc) AS last_played,
                  SUM(p.played_at_utc >= ?) AS recent_plays
           FROM tracks t
           LEFT JOIN track_love l USING (track_id)
           LEFT JOIN plays p USING (track_id)
           GROUP BY t.track_id""", (recent_from,)):
        styles = json.loads(r["secondary_styles_json"] or "[]")
        songs[r["track_id"]] = Song(
            r["track_id"], r["artist"], r["title"], r["spotify_uri"], r["youtube_video_id"], r["search_fallback"],
            r["featured_json"], r["primary_style"], [tidy(s) for s in styles], r["release_year"], r["country"],
            r["loved"], r["plays"], r["recent_plays"] or 0, r["first_played"], r["last_played"])
    for tid, value in conn.execute("SELECT track_id, value FROM track_tags WHERE kind = 'language'"):
        if tid in songs:
            songs[tid].languages.add(value)
    return songs


def _shared(conn: sqlite3.Connection, now: datetime | None) -> dict[str, Song]:
    """The library as of today, read once for every list. Shared: don't change it."""
    return library(conn, now) if now else cached(conn, ("library",), lambda: library(conn))


def _sessions(conn: sqlite3.Connection) -> list[set[str]]:
    """Your listening sessions (plays less than 20 minutes apart), as sets of songs."""
    out: list[set[str]] = []
    prev: datetime | None = None
    for tid, at in conn.execute("SELECT track_id, played_at_utc FROM plays ORDER BY played_at_utc"):
        t = db.from_iso(at)
        if prev is None or t - prev >= SESSION_GAP:
            out.append(set())
        out[-1].add(tid)
        prev = t
    return [s for s in out if len(s) > 1]


def similar(conn: sqlite3.Connection, songs: dict[str, Song], track_id: str | None = None,
            artist: str | None = None) -> list[tuple[Song, float, str]]:
    """Songs like one song, or like one artist: shared styles, and how often you played them in
    the same sessions. An artist's own songs are left out of "like this artist"."""
    if track_id:
        seeds = {track_id} if track_id in songs else set()
    else:
        key = compact(artist or "")
        seeds = {t for t, s in songs.items() if compact(s.artist) == key}
    if not seeds:
        return []
    seed_styles: Counter = Counter()
    for t in seeds:
        seed_styles.update(songs[t].style_keys)
    seed_keys = set(seed_styles)
    together: Counter = Counter()
    for session in _sessions(conn):
        if session & seeds:
            together.update(session - seeds)
    seed_artist = songs[next(iter(seeds))].artist if track_id else None
    out = []
    for tid, s in songs.items():
        if tid in seeds or (artist and compact(s.artist) == compact(artist)):
            continue
        keys = s.style_keys
        shared = keys & seed_keys
        style_score = len(shared) / len(keys | seed_keys) if keys and seed_keys else 0.0
        with_score = min(1.0, together[tid] / 3)
        same_artist = 0.15 if seed_artist and compact(s.artist) == compact(seed_artist) else 0.0
        score = 0.6 * style_score + 0.4 * with_score + same_artist
        if score <= 0.1:
            continue
        why = []
        if shared:
            why.append("Shares " + ", ".join(sorted((tidy(x) for x in shared), key=len)[:3]))
        if together[tid]:
            why.append(f"{together[tid]} sessions together")
        if same_artist:
            why.append("Same artist")
        out.append((s, score + s.plays / 1e6, " · ".join(why)))
    out.sort(key=lambda x: -x[1])
    # Songs by one artist share that artist's styles, so one artist could fill the list:
    # keep at most 3 per artist (2 by the song's own artist), the rest after them.
    per_artist: Counter = Counter()
    first, later = [], []
    for row in out:
        k = compact(row[0].artist)
        per_artist[k] += 1
        cap = SAME_ARTIST_CAP if seed_artist and k == compact(seed_artist) else ARTIST_CAP
        (first if per_artist[k] <= cap else later).append(row)
    return first + later


def _ago(days: float) -> str:
    if days == float("inf"):
        return "never played"
    return f"last played {days / 365:.1f} years ago" if days >= 365 else f"last played {int(days // 30)} months ago"


@dataclass
class Filters:
    type: str | None = None          # main genre: "Rock"
    sub: str | None = None           # one of the song's styles: "Alternative rock"
    decade: int | None = None
    country: str | None = None
    language: str | None = None

    def keep(self, s: Song) -> bool:
        if self.type and (s.primary_style or "Unclassified") != self.type:
            return False
        if self.sub and style_key(self.sub) not in s.style_keys:
            return False
        if self.decade and not (s.release_year and s.release_year // 10 * 10 == self.decade):
            return False
        if self.country and s.country != self.country:
            return False
        if self.language and self.language not in s.languages:
            return False
        return True


SORTS = {
    "plays": lambda s: -s.plays,
    "recent": lambda s: "" if not s.last_played else "".join(chr(255 - ord(c)) for c in s.last_played),
    "forgotten": lambda s: s.last_played or "",
    "release": lambda s: -(s.release_year or 0),
    "title": lambda s: s.title.lower(),
}


def playlist(conn: sqlite3.Connection, kind: str, f: Filters | None = None, sort: str | None = None,
             track_id: str | None = None, artist: str | None = None, limit: int = 100,
             now: datetime | None = None) -> dict:
    """One playlist: its songs (best first, or in the chosen order) and a YouTube queue."""
    songs = _shared(conn, now)
    now = now or _now()
    f = f or Filters()
    rows: list[tuple[Song, str]]
    title, desc = READY.get(kind, ("", ""))
    if kind == "similar":
        found = similar(conn, songs, track_id, artist)
        rows = [(s, why) for s, _, why in found if f.keep(s)]
        seed = songs[track_id].title if track_id and track_id in songs else artist
        title, desc = f"Like {seed}", "Shared styles, and songs you play in the same sessions"
    elif kind == "old_love":
        rows = [(s, _ago(_days_since(s.last_played, now))) for s in songs.values()
                if s.loved and _days_since(s.last_played, now) >= OLD_LOVE_DAYS and f.keep(s)]
        rows.sort(key=lambda x: -x[0].plays)
    elif kind == "rediscover":
        rows = [(s, f"{s.plays} plays · {_ago(_days_since(s.last_played, now))}") for s in songs.values()
                if not s.loved and s.plays >= REDISCOVER_MIN_PLAYS
                and _days_since(s.last_played, now) >= REDISCOVER_DAYS and f.keep(s)]
        rows.sort(key=lambda x: -x[0].plays)
    elif kind == "most_played":
        rows = [(s, "") for s in songs.values() if s.plays and f.keep(s)]
        rows.sort(key=lambda x: -x[0].plays)
    elif kind == "recent_favourites":
        rows = [(s, f"{s.recent_plays} plays in 60 days") for s in songs.values() if s.recent_plays and f.keep(s)]
        rows.sort(key=lambda x: -x[0].recent_plays)
    elif kind == "never_loved":
        rows = [(s, "") for s in songs.values() if not s.loved and s.plays >= 10 and f.keep(s)]
        rows.sort(key=lambda x: -x[0].plays)
    elif kind == "all":
        rows = [(s, "") for s in songs.values() if f.keep(s)]
        rows.sort(key=lambda x: -x[0].plays)
        parts = [f.sub or f.type, f"{f.decade}s" if f.decade else None, f.country, f.language]
        title = " · ".join(p for p in parts if p) or "All your music"
        desc = "Filtered from your whole library"
    else:
        raise ValueError(kind)
    if sort == "random":
        random.shuffle(rows)
    elif sort in SORTS:
        rows.sort(key=lambda x: SORTS[sort](x[0]))
    picked = rows[:limit]
    return {
        "kind": kind, "title": title, "description": desc, "count": len(rows),
        "tracks": [s.out(why) for s, why in picked],
        "youtube_ids": [s.youtube_video_id for s, _ in rows if s.youtube_video_id][:YOUTUBE_QUEUE],
    }


def overview(conn: sqlite3.Connection, now: datetime | None = None) -> dict:
    """The Playlists page: ready-made lists with a preview, and the type → sub-type tree."""
    ready = []
    for kind in READY:
        p = playlist(conn, kind, limit=4, now=now)
        ready.append({"kind": kind, "title": p["title"], "description": p["description"],
                      "count": p["count"], "preview": [f"{t['title']} — {t['artist']}" for t in p["tracks"]]})
    songs = _shared(conn, now)
    types: dict[str, dict] = defaultdict(lambda: {"tracks": 0, "plays": 0, "subs": Counter(), "names": {}})
    decades, countries, languages = Counter(), Counter(), Counter()
    for s in songs.values():
        if not s.plays and not s.loved:
            continue
        t = types[s.primary_style or "Unclassified"]
        t["tracks"] += 1
        t["plays"] += s.plays
        for name in s.styles:
            k = style_key(name)
            t["subs"][k] += 1
            t["names"].setdefault(k, name)
        if s.release_year:
            decades[s.release_year // 10 * 10] += 1
        if s.country:
            countries[s.country] += 1
        for lang in s.languages:
            languages[lang] += 1
    tree = [{"type": name, "tracks": t["tracks"], "plays": t["plays"],
             "subtypes": [{"style": t["names"][k], "tracks": n} for k, n in t["subs"].most_common() if n >= 3]}
            for name, t in sorted(types.items(), key=lambda kv: (kv[0] == "Unclassified", -kv[1]["plays"]))]
    return {
        "ready": ready, "types": tree,
        "decades": [{"decade": d, "tracks": n} for d, n in sorted(decades.items())],
        "countries": [{"country": c, "tracks": n} for c, n in countries.most_common()],
        "languages": [{"language": lang, "tracks": n} for lang, n in languages.most_common()],
    }
