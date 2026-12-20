"""My board (the home page's widgets) and the yearly Wrapped recap.

Both are read-only summaries of `plays`, computed on demand like metrics.py. Each board
widget gets the track ids it is about, so phase 2 can turn any card into a playlist.
"""

from __future__ import annotations

import random
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta

from . import metrics
from .credits import Credits

GENRE_OTHER = {"Other", None, "unclassified"}
MILESTONES = (100, 250, 500, 1000, 1500, 2000, 2500, 3000, 4000, 5000, 7500, 10000)


def _iso(d: date) -> str:
    return datetime(d.year, d.month, d.day).isoformat() + "Z"


def _tracks(conn: sqlite3.Connection, counts: Counter, limit: int) -> list[dict]:
    ids = [tid for tid, _ in counts.most_common(limit)]
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    info = {r["track_id"]: dict(r) for r in conn.execute(
        f"SELECT track_id, artist, title, spotify_uri, youtube_video_id, search_fallback FROM tracks WHERE track_id IN ({q})",
        ids)}
    return [{**info[t], "plays": counts[t]} for t in ids if t in info]


def _genre_mix(rows) -> list[dict]:
    genres = Counter(r["primary_style"] for r in rows if r["primary_style"] not in GENRE_OTHER)
    total = sum(genres.values())
    return [{"genre": g, "pct": round(100 * n / total)} for g, n in genres.most_common(4)] if total else []


def board(conn: sqlite3.Connection, today: date | None = None) -> dict:
    tz = metrics._tz(conn)
    today = today or datetime.now(tz).date()
    rows = metrics._rows(conn, metrics.Filters())
    local = [(metrics._local(r["played_at_utc"], tz).date(), r) for r in rows]
    cred = Credits(conn)

    recent = [r for d, r in local if d > today - timedelta(days=30)]
    year_rows = [r for d, r in local if d.year == today.year]
    month_rows = [r for d, r in local if (d.year, d.month) == (today.year, today.month)]
    last_year_day = today.replace(year=today.year - 1) if not (today.month == 2 and today.day == 29) else today - timedelta(days=366)
    that_day = Counter(r["track_id"] for d, r in local if d == last_year_day)

    loved_forgotten = conn.execute(
        """SELECT COUNT(*) FROM track_love l WHERE l.is_loved = 1 AND NOT EXISTS (
               SELECT 1 FROM plays p WHERE p.track_id = l.track_id AND p.played_at_utc >= ?)""",
        (_iso(today - timedelta(days=365)),)).fetchone()[0]
    forgotten = conn.execute(
        """SELECT t.track_id, t.artist, t.title, t.spotify_uri, t.youtube_video_id, t.search_fallback,
                  (SELECT COUNT(*) FROM plays p WHERE p.track_id = t.track_id) AS plays
           FROM track_love l JOIN tracks t USING (track_id)
           WHERE l.is_loved = 1 AND NOT EXISTS (
               SELECT 1 FROM plays p WHERE p.track_id = l.track_id AND p.played_at_utc >= ?)
           ORDER BY plays DESC LIMIT 30""", (_iso(today - timedelta(days=365)),)).fetchall()

    artists = Counter()
    for _, r in local:
        for key in cred.keys(r["track_id"], r["artist"]):
            artists[key] += 1
    milestone = None
    if artists:
        key, n = artists.most_common(1)[0]
        goal = next((m for m in MILESTONES if m > n), (n // 1000 + 1) * 1000)
        milestone = {"artist": cred.name(key), "plays": n, "goal": goal}

    first_seen: dict[str, date] = {}
    for d, r in local:
        first_seen.setdefault(r["track_id"], d)
    year_songs = {r["track_id"] for r in year_rows}
    new_songs = [t for t in year_songs if first_seen[t].year == today.year]
    seen_artists: set[str] = set()
    new_artists = 0
    for d, r in local:
        for key in cred.keys(r["track_id"], r["artist"]):
            if key not in seen_artists:
                seen_artists.add(key)
                new_artists += d.year == today.year

    decades = Counter(r["release_year"] // 10 * 10 for r in year_rows if r["release_year"])
    dated = sum(decades.values())

    hours = [0] * 24
    for _, r in local:
        hours[metrics._local(r["played_at_utc"], tz).hour] += 1

    memory = None
    mems = conn.execute(
        """SELECT m.memory_id, m.title, COUNT(tm.track_id) AS songs FROM memories m
           JOIN track_memories tm USING (memory_id) GROUP BY m.memory_id""").fetchall()
    if mems:
        pick = random.Random(today.toordinal()).choice(mems)   # one memory per day
        memory = dict(pick)

    days = metrics.listening_days(conn, metrics.Filters())
    countries = Counter(r["country"] for r in year_rows if r["country"])
    return {
        "today": today.isoformat(),
        "on_repeat": _tracks(conn, Counter(r["track_id"] for r in recent), 5),
        "this_day": {"date": last_year_day.isoformat(), "plays": sum(that_day.values()),
                     "tracks": _tracks(conn, that_day, 5)},
        "forgotten": {"count": loved_forgotten, "tracks": [dict(r) for r in forgotten[:5]]},
        "style_mix": _genre_mix(month_rows),
        "streak": {"current": days["current_streak"], "record": days["longest_streak"]},
        "milestone": milestone,
        "clock": hours,
        "to_decide": conn.execute("SELECT COUNT(*) FROM love_proposals WHERE status = 'pending'").fetchone()[0],
        "discovery": {"year": today.year, "new_pct": round(100 * len(new_songs) / len(year_songs)) if year_songs else 0,
                      "new_artists": new_artists},
        "era": [{"decade": d, "pct": round(100 * n / dated)} for d, n in decades.most_common(3)] if dated else [],
        "countries": [{"country": c, "plays": n} for c, n in countries.most_common(4)],
        "memory": memory,
    }


def wrapped(conn: sqlite3.Connection, year: int) -> dict:
    """The yearly recap: a few big facts, the way streaming services tell them."""
    tz = metrics._tz(conn)
    rows = [r for r in metrics._rows(conn, metrics.Filters()) if metrics._local(r["played_at_utc"], tz).year in (year, year - 1)]
    this = [r for r in rows if metrics._local(r["played_at_utc"], tz).year == year]
    before = [r for r in rows if metrics._local(r["played_at_utc"], tz).year == year - 1]
    if not this:
        return {"year": year, "plays": 0}
    cred = Credits(conn)
    ms = sum(r["ms_played"] or r["ms_estimated"] or 0 for r in this)
    months = Counter(metrics._local(r["played_at_utc"], tz).strftime("%Y-%m") for r in this)
    artists = Counter()
    for r in this:
        for key in cred.keys(r["track_id"], r["artist"]):
            artists[key] += 1
    top_key = artists.most_common(1)[0][0]
    years_top = sum(1 for y in metrics.year_by_year(conn, metrics.Filters())
                    if y["top_artist"] and cred.name(top_key) == y["top_artist"])
    weekday_hours = Counter(metrics._local(r["played_at_utc"], tz).hour for r in this
                            if metrics._local(r["played_at_utc"], tz).weekday() < 5)
    peak = weekday_hours.most_common(1)[0][0] if weekday_hours else None
    part = ("Night owl" if peak is not None and (peak >= 22 or peak < 5) else
            "Morning listener" if peak is not None and peak < 12 else
            "Afternoon listener" if peak is not None and peak < 18 else "Evening listener")
    first_seen: dict[str, str] = {}
    for r in metrics._rows(conn, metrics.Filters()):
        first_seen.setdefault(r["track_id"], r["played_at_utc"])
    songs = {r["track_id"] for r in this}
    new_songs = sum(1 for t in songs if metrics._local(first_seen[t], tz).year == year)
    decades = Counter(r["release_year"] // 10 * 10 for r in this if r["release_year"])
    new_artists = next((y["new_artists"] for y in metrics.year_by_year(conn, metrics.Filters()) if y["year"] == year), 0)
    return {
        "year": year,
        "plays": len(this), "hours": round(ms / 3_600_000),
        "vs_last_year_pct": round(100 * (len(this) - len(before)) / len(before)) if before else None,
        "top_month": max(months, key=months.get), "top_month_plays": max(months.values()),
        "top_artist": cred.name(top_key), "top_artist_plays": artists[top_key], "top_artist_years": years_top,
        "top_tracks": _tracks(conn, Counter(r["track_id"] for r in this), 5),
        "genres": _genre_mix(this),
        "clock": {"label": part, "peak_hour": peak},
        "decade": ({"decade": decades.most_common(1)[0][0],
                    "pct": round(100 * decades.most_common(1)[0][1] / sum(decades.values()))} if decades else None),
        "songs": len(songs), "new_songs_pct": round(100 * new_songs / len(songs)),
        "new_artists": new_artists,
    }

