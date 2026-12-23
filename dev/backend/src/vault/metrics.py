"""Dashboard metrics. See docs/metrics-and-dashboard.md.

Everything is computed on demand from `plays`; time bucketing happens in Python so the
display timezone (with DST) is respected. Fine for a personal dataset.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import db
from .credits import Credits, compact

COUNTED = "(p.is_complete = 1 OR p.is_complete IS NULL)"
SESSION_GAP = timedelta(minutes=20)


@dataclass
class Filters:
    scope: str = "all"                  # all | love
    start: str | None = None            # ISO UTC, inclusive
    end: str | None = None              # ISO UTC, exclusive
    platforms: tuple[str, ...] = ()     # empty = all
    accounts: tuple[str, ...] = ()      # empty = all

    def where(self) -> tuple[str, list]:
        clauses, params = [COUNTED], []
        if self.scope == "love":
            clauses.append("p.track_id IN (SELECT track_id FROM track_love WHERE is_loved = 1)")
        if self.start:
            clauses.append("p.played_at_utc >= ?")
            params.append(self.start)
        if self.end:
            clauses.append("p.played_at_utc < ?")
            params.append(self.end)
        if self.platforms:
            clauses.append(f"p.platform IN ({','.join('?' * len(self.platforms))})")
            params.extend(self.platforms)
        if self.accounts:
            clauses.append(f"p.account IN ({','.join('?' * len(self.accounts))})")
            params.extend(self.accounts)
        return " AND ".join(clauses), params


def _tz(conn) -> ZoneInfo:
    try:
        return ZoneInfo(db.get_setting(conn, "display_timezone", "UTC") or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _rows(conn: sqlite3.Connection, f: Filters) -> list[sqlite3.Row]:
    where, params = f.where()
    return conn.execute(
        f"""SELECT p.played_at_utc, p.track_id, p.platform, p.device_type, p.ms_played, p.ms_estimated,
                   t.artist, t.title, t.primary_style, t.release_year, t.country
            FROM plays p JOIN tracks t USING (track_id)
            WHERE {where} ORDER BY p.played_at_utc""", params).fetchall()


def _local(value: str, tz: ZoneInfo) -> datetime:
    return db.from_iso(value).astimezone(tz)


# ------------------------------------------------------------------ panels
def overview(conn, f: Filters) -> dict:
    rows = _rows(conn, f)
    tz = _tz(conn)
    by_month: dict[str, dict] = defaultdict(lambda: {"plays": 0, "ms": 0})
    tracks, artists = Counter(), Counter()
    cred = Credits(conn)
    ms_total = ms_est = 0
    for r in rows:
        m = _local(r["played_at_utc"], tz).strftime("%Y-%m")
        by_month[m]["plays"] += 1
        # Real Spotify time first; otherwise the YouTube estimate (see listening.py).
        if r["ms_played"]:
            by_month[m]["ms"] += r["ms_played"]
            ms_total += r["ms_played"]
        elif r["ms_estimated"]:
            by_month[m]["ms"] += r["ms_estimated"]
            ms_est += r["ms_estimated"]
        tracks[r["track_id"]] += 1
        for key in cred.keys(r["track_id"], r["artist"]):   # every artist of the track gets the play
            artists[key] += 1
    top_ids = [tid for tid, _ in tracks.most_common(10)]
    info = {}
    if top_ids:
        q = ",".join("?" * len(top_ids))
        info = {row["track_id"]: dict(row) for row in conn.execute(
            f"""SELECT t.track_id, t.artist, t.title, t.spotify_uri, t.youtube_video_id, t.search_fallback,
                       COALESCE(l.is_loved, 0) AS loved
                FROM tracks t LEFT JOIN track_love l USING (track_id) WHERE t.track_id IN ({q})""",
            top_ids)}
    return {
        "plays": len(rows),
        "hours": round((ms_total + ms_est) / 3_600_000, 1),
        "hours_exact": round(ms_total / 3_600_000, 1),
        "hours_estimated": round(ms_est / 3_600_000, 1),
        "plays_with_duration": sum(1 for r in rows if r["ms_played"]),
        "plays_estimated": sum(1 for r in rows if not r["ms_played"] and r["ms_estimated"]),
        "unique_tracks": len(tracks),
        "unique_artists": len(artists),
        "by_month": [{"month": k, "plays": v["plays"], "hours": round(v["ms"] / 3_600_000, 1)}
                     for k, v in sorted(by_month.items())],
        "top_tracks": [{**info[tid], "plays": tracks[tid]} for tid in top_ids if tid in info],
        "top_artists": [{"artist": cred.name(a), "plays": n} for a, n in artists.most_common(10)],
    }


def heatmap(conn, f: Filters) -> list[list[int]]:
    """7 x 24 grid, Monday = 0."""
    grid = [[0] * 24 for _ in range(7)]
    tz = _tz(conn)
    for r in _rows(conn, f):
        d = _local(r["played_at_utc"], tz)
        grid[d.weekday()][d.hour] += 1
    return grid


def where_i_listen(conn, f: Filters) -> dict:
    rows = _rows(conn, f)
    return {
        "platforms": dict(Counter(r["platform"] for r in rows)),
        "devices": dict(Counter(r["device_type"] or "unknown" for r in rows if r["platform"] == "spotify")),
    }


def styles_over_time(conn, f: Filters) -> list[dict]:
    tz = _tz(conn)
    out: dict[str, Counter] = defaultdict(Counter)
    for r in _rows(conn, f):
        out[_local(r["played_at_utc"], tz).strftime("%Y-%m")][r["primary_style"] or "unclassified"] += 1
    return [{"month": m, "styles": dict(c)} for m, c in sorted(out.items())]


def love_matrix(conn, f: Filters, limit: int = 600) -> list[dict]:
    where, params = f.where()
    rows = conn.execute(
        f"""WITH pc AS (SELECT p.track_id, COUNT(*) AS plays FROM plays p WHERE {where} GROUP BY p.track_id)
            SELECT t.track_id, t.artist, t.title, COALESCE(pc.plays, 0) AS plays,
                   COALESCE(l.is_loved, 0) AS loved,
                   (SELECT COUNT(*) FROM track_memories tm WHERE tm.track_id = t.track_id) AS memories
            FROM tracks t
            LEFT JOIN pc USING (track_id)
            LEFT JOIN track_love l USING (track_id)
            WHERE pc.plays > 0 OR l.is_loved = 1
            ORDER BY (COALESCE(l.is_loved, 0) = 1) DESC, plays DESC
            LIMIT ?""", (*params, limit)).fetchall()
    return [dict(r) for r in rows]


def sessions(conn, f: Filters) -> dict:
    rows = _rows(conn, f)
    if not rows:
        return {"count": 0, "avg_plays": 0, "longest_plays": 0, "longest_start": None}
    count, current, longest, longest_start, start = 1, 1, 1, rows[0]["played_at_utc"], rows[0]["played_at_utc"]
    prev = db.from_iso(rows[0]["played_at_utc"])
    for r in rows[1:]:
        t = db.from_iso(r["played_at_utc"])
        if t - prev < SESSION_GAP:
            current += 1
        else:
            count += 1
            current, start = 1, r["played_at_utc"]
        if current > longest:
            longest, longest_start = current, start
        prev = t
    return {"count": count, "avg_plays": round(len(rows) / count, 1),
            "longest_plays": longest, "longest_start": longest_start}


def comebacks(conn, f: Filters, min_gap_days: int = 365, limit: int = 20) -> list[dict]:
    by_track: dict[str, list[str]] = defaultdict(list)
    names = {}
    # Look at all history (a comeback needs the earlier plays), then keep returns inside the range.
    for r in _rows(conn, Filters(scope=f.scope, platforms=f.platforms, accounts=f.accounts)):
        by_track[r["track_id"]].append(r["played_at_utc"])
        names[r["track_id"]] = (r["artist"], r["title"])
    out = []
    for tid, times in by_track.items():
        for a, b in pairwise(times):
            gap = (db.from_iso(b) - db.from_iso(a)).days
            if gap >= min_gap_days and (not f.start or b >= f.start) and (not f.end or b < f.end):
                out.append({"track_id": tid, "artist": names[tid][0], "title": names[tid][1],
                            "gap_days": gap, "returned_at": b})
    out.sort(key=lambda x: x["returned_at"], reverse=True)
    return out[:limit]


def discovery(conn, f: Filters) -> list[dict]:
    """Per month: share of distinct tracks heard for the first time ever."""
    tz = _tz(conn)
    first = {r[0]: r[1] for r in conn.execute(
        "SELECT track_id, MIN(played_at_utc) FROM plays p WHERE " + COUNTED + " GROUP BY track_id")}
    months: dict[str, set] = defaultdict(set)
    for r in _rows(conn, f):
        months[_local(r["played_at_utc"], tz).strftime("%Y-%m")].add(r["track_id"])
    out = []
    for m, tids in sorted(months.items()):
        new = sum(1 for t in tids if _local(first[t], tz).strftime("%Y-%m") == m)
        out.append({"month": m, "tracks": len(tids), "new": new, "new_pct": round(100 * new / len(tids), 1)})
    return out


def phase_decay(conn, f: Filters, min_plays: int = 11, quiet_months: int = 6) -> list[dict]:
    """> 10 plays in one calendar month, then 0 plays in the following two quarters."""
    tz = _tz(conn)
    counts: dict[str, Counter] = defaultdict(Counter)
    names = {}
    for r in _rows(conn, Filters(scope=f.scope, platforms=f.platforms, accounts=f.accounts)):
        counts[r["track_id"]][_local(r["played_at_utc"], tz).strftime("%Y-%m")] += 1
        names[r["track_id"]] = (r["artist"], r["title"])
    now = datetime.now(tz).strftime("%Y-%m")

    def add_months(ym: str, n: int) -> str:
        y, m = map(int, ym.split("-"))
        y, m = y + (m - 1 + n) // 12, (m - 1 + n) % 12 + 1
        return f"{y:04d}-{m:02d}"

    out = []
    for tid, c in counts.items():
        for month, n in c.items():
            end = add_months(month, quiet_months)
            if n >= min_plays and end <= now and not any(month < k <= end for k in c):
                out.append({"track_id": tid, "artist": names[tid][0], "title": names[tid][1],
                            "month": month, "plays": n})
    return sorted(out, key=lambda x: x["month"], reverse=True)


def nostalgia(conn, f: Filters) -> list[dict]:
    tz = _tz(conn)
    gaps: dict[str, list[int]] = defaultdict(list)
    for r in _rows(conn, f):
        if r["release_year"]:
            y = _local(r["played_at_utc"], tz).year
            gaps[str(y)].append(y - r["release_year"])
    return [{"year": y, "avg_gap": round(sum(g) / len(g), 1), "plays": len(g)} for y, g in sorted(gaps.items())]


def release_eras(conn, f: Filters) -> dict:
    """Which eras you listen to, and when: plays by release decade, per listening year."""
    tz = _tz(conn)
    rows = _rows(conn, f)
    known = [r for r in rows if r["release_year"]]
    decades: Counter = Counter()
    by_year: dict[int, Counter] = defaultdict(Counter)
    fresh: Counter = Counter()             # songs out that year or the year before
    tracks: dict[int, Counter] = defaultdict(Counter)
    info: dict[str, dict] = {}
    for r in known:
        decade = r["release_year"] // 10 * 10
        year = _local(r["played_at_utc"], tz).year
        decades[decade] += 1
        by_year[year][decade] += 1
        if 0 <= year - r["release_year"] <= 1:
            fresh[year] += 1
        tracks[decade][r["track_id"]] += 1
        info[r["track_id"]] = {"track_id": r["track_id"], "artist": r["artist"], "title": r["title"],
                               "release_year": r["release_year"]}
    return {
        "plays": len(rows),
        "plays_known": len(known),
        "coverage_pct": round(100 * len(known) / len(rows), 1) if rows else 0,
        "decades": [{"decade": d, "plays": n} for d, n in sorted(decades.items())],
        "by_year": [{"year": y, "plays": sum(c.values()), "new_pct": round(100 * fresh[y] / sum(c.values()), 1),
                     "decades": {str(d): n for d, n in sorted(c.items())}} for y, c in sorted(by_year.items())],
        "top_by_decade": [{"decade": d, "tracks": [{**info[t], "plays": n} for t, n in tracks[d].most_common(3)]}
                          for d in sorted(tracks, reverse=True)],
    }


def countries(conn, f: Filters, limit: int = 20) -> dict:
    """Where the music you play comes from (the artist's country, from MusicBrainz)."""
    rows = _rows(conn, f)
    cred = Credits(conn)
    plays: Counter = Counter(r["country"] for r in rows if r["country"])
    artists: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r["country"]:   # the main artist's country
            artists[r["country"]][compact(r["artist"])] += 1
    return {
        "coverage_pct": round(100 * sum(plays.values()) / len(rows), 1) if rows else 0,
        "total": len(plays),
        "countries": [{"country": c, "plays": n, "artist_count": len(artists[c]),
                       "artists": [cred.name(a) for a, _ in artists[c].most_common(3)]}
                      for c, n in plays.most_common(limit)],
    }


def year_by_year(conn, f: Filters) -> list[dict]:
    """A short recap per listening year: plays, hours, top artist, top track, top genre."""
    tz = _tz(conn)
    years: dict[int, dict] = defaultdict(lambda: {"plays": 0, "ms": 0, "artists": Counter(), "tracks": Counter(),
                                                  "genres": Counter(), "new_artists": 0})
    info: dict[str, tuple[str, str]] = {}
    seen_artists: set[str] = set()
    cred = Credits(conn)
    for r in _rows(conn, f):      # oldest first
        y = years[_local(r["played_at_utc"], tz).year]
        y["plays"] += 1
        y["ms"] += r["ms_played"] or r["ms_estimated"] or 0
        keys = cred.keys(r["track_id"], r["artist"])
        for key in keys:
            y["artists"][key] += 1
        y["tracks"][r["track_id"]] += 1
        if r["primary_style"]:
            y["genres"][r["primary_style"]] += 1
        for key in keys:
            if key not in seen_artists:
                seen_artists.add(key)
                y["new_artists"] += 1
        info[r["track_id"]] = (r["artist"], r["title"])
    out = []
    for year, y in sorted(years.items(), reverse=True):
        top_track = y["tracks"].most_common(1)
        out.append({
            "year": year, "plays": y["plays"], "hours": round(y["ms"] / 3_600_000, 1),
            "songs": len(y["tracks"]), "artists": len(y["artists"]), "new_artists": y["new_artists"],
            "top_artist": cred.name(y["artists"].most_common(1)[0][0]) if y["artists"] else None,
            "top_track": ({"track_id": top_track[0][0], "artist": info[top_track[0][0]][0],
                           "title": info[top_track[0][0]][1], "plays": top_track[0][1]} if top_track else None),
            "top_genre": y["genres"].most_common(1)[0][0] if y["genres"] else None,
        })
    return out


def ratios(conn, f: Filters) -> dict:
    all_f = Filters(scope="all", start=f.start, end=f.end, platforms=f.platforms, accounts=f.accounts)
    where, params = all_f.where()
    total, loved = conn.execute(
        f"""SELECT COUNT(*), SUM(CASE WHEN p.track_id IN (SELECT track_id FROM track_love WHERE is_loved = 1)
                                   THEN 1 ELSE 0 END)
            FROM plays p WHERE {where}""", params).fetchone()
    loved_tracks, with_memory = conn.execute(
        """SELECT COUNT(*), SUM(CASE WHEN EXISTS (SELECT 1 FROM track_memories tm
                                                  WHERE tm.track_id = l.track_id) THEN 1 ELSE 0 END)
           FROM track_love l WHERE l.is_loved = 1""").fetchone()
    return {
        "love_to_play_pct": round(100 * (loved or 0) / total, 1) if total else 0,
        "loved_tracks": loved_tracks,
        "memory_coverage_pct": round(100 * (with_memory or 0) / loved_tracks, 1) if loved_tracks else 0,
    }


def variety(conn, f: Filters) -> dict:
    """How many different songs, artists, genres, decades: explorer or loyal?"""
    rows = _rows(conn, f)
    cred = Credits(conn)
    songs: Counter = Counter(r["track_id"] for r in rows)
    artists: Counter = Counter()
    for r in rows:
        for key in cred.keys(r["track_id"], r["artist"]):
            artists[key] += 1
    top10 = sum(n for _, n in artists.most_common(10))
    genres = {r["primary_style"] for r in rows if r["primary_style"] and r["primary_style"] != "Other"}
    decades = {r["release_year"] // 10 * 10 for r in rows if r["release_year"]}
    countries = {r["country"] for r in rows if r["country"]}
    return {
        "songs": len(songs), "songs_once": sum(1 for n in songs.values() if n == 1),
        "songs_ten_plus": sum(1 for n in songs.values() if n >= 10),
        "artists": len(artists), "artists_once": sum(1 for n in artists.values() if n == 1),
        "artists_fifty_plus": sum(1 for n in artists.values() if n >= 50),
        "top10_artists_pct": round(100 * top10 / len(rows), 1) if rows else 0,
        "genres": len(genres), "decades": len(decades), "countries": len(countries),
        "memories": conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0],
    }


def listening_days(conn, f: Filters) -> dict:
    """Days with music, streaks and hours per day (local dates)."""
    tz = _tz(conn)
    rows = _rows(conn, f)
    if not rows:
        return {"days": 0, "span_days": 0, "longest_streak": 0, "longest_streak_end": None,
                "current_streak": 0, "hours_per_day": 0}
    days = sorted({_local(r["played_at_utc"], tz).date() for r in rows})
    best, run, best_end = 1, 1, days[0]
    for a, b in pairwise(days):
        run = run + 1 if (b - a).days == 1 else 1
        if run > best:
            best, best_end = run, b
    today = datetime.now(tz).date()
    end = min(today, _local(f.end, tz).date() - timedelta(days=1)) if f.end else today
    start = _local(f.start, tz).date() if f.start else days[0]
    span = (end - start).days + 1
    current = 0
    if days[-1] >= today - timedelta(days=1):    # today or yesterday keeps the streak alive
        current = 1
        for a, b in pairwise(reversed(days)):
            if (a - b).days != 1:
                break
            current += 1
    ms = sum(r["ms_played"] or r["ms_estimated"] or 0 for r in rows)
    return {"days": len(days), "span_days": span, "longest_streak": best, "longest_streak_end": best_end.isoformat(),
            "current_streak": current, "hours_per_day": round(ms / 3_600_000 / span, 2) if span else 0}


def dashboard(conn, f: Filters) -> dict:
    return {
        "variety": variety(conn, f),
        "days": listening_days(conn, f),
        "overview": overview(conn, f),
        "heatmap": heatmap(conn, f),
        "where": where_i_listen(conn, f),
        "styles": styles_over_time(conn, f),
        "matrix": love_matrix(conn, f),
        "sessions": sessions(conn, f),
        "comebacks": comebacks(conn, f),
        "discovery": discovery(conn, f),
        "phase_decay": phase_decay(conn, f)[:20],
        "nostalgia": nostalgia(conn, f),
        "eras": release_eras(conn, f),
        "countries": countries(conn, f),
        "years": year_by_year(conn, f),
        "ratios": ratios(conn, f),
    }
