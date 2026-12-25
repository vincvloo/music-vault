"""A year in review: what made this year yours."""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta

from . import eras, metrics
from .board import _facts, _tracks

AWAY_DAYS = 365


def years(conn: sqlite3.Connection) -> list[int]:
    plays, _, _ = eras._load(conn)
    return sorted({int(m[:4]) for m in plays}, reverse=True)


def review(conn: sqlite3.Connection, year: int | None = None, today: date | None = None) -> dict | None:
    plays, keys, cred = eras._load(conn)
    known = years(conn)
    if not known:
        return None
    year = year or known[0]
    if year not in known:
        raise KeyError(year)
    today = today or datetime.now(metrics._tz(conn)).date()
    so_far = today.year == year and (today.month, today.day) != (12, 31)

    first_song: dict[str, datetime] = {}
    first_artist: dict[str, datetime] = {}
    before: dict[str, datetime] = {}                    # last play of a song before this year
    back: dict[str, datetime] = {}                      # its first play this year
    rows, last_year = [], 0
    for m in sorted(plays):
        for dt, r in plays[m]:
            tid = r["track_id"]
            first_song.setdefault(tid, dt)
            for k in keys[tid]:
                first_artist.setdefault(k, dt)
            if dt.year < year:
                before[tid] = dt
                last_year += dt.year == year - 1 and (not so_far or (dt.month, dt.day) <= (today.month, today.day))
            elif dt.year == year:
                back.setdefault(tid, dt)
                rows.append((dt, r, keys[tid]))
    facts = _facts(conn, cred, rows, first_song, first_artist, lambda d: d.year == year)
    songs = Counter(r["track_id"] for _, r, _ in rows)
    artists = Counter(k for *_, ks in rows for k in ks)
    days = Counter(dt.date() for dt, *_ in rows)
    big, most = max(days.items(), key=lambda x: (x[1], x[0]))
    streak = best = 0
    for d in sorted(days):
        streak = streak + 1 if d - timedelta(days=1) in days else 1
        best = max(best, streak)
    months = Counter(dt.month for dt, *_ in rows)
    fresh = Counter({t: n for t, n in songs.items() if first_song[t].year == year})
    returned = Counter({t: n for t, n in songs.items() if n >= 3 and t in before and (back[t] - before[t]).days >= AWAY_DAYS})
    has_past = known[-1] < year
    span = (f"{year}-01", f"{year}-12")
    return {
        **facts, "year": year, "years": known, "so_far": so_far, "until": today.isoformat() if so_far else None,
        "plays_change_pct": round(100 * (len(rows) - last_year) / last_year) if last_year >= 100 else None,
        "months": [months[m] for m in range(1, 13)],
        "days": len(days), "streak": best,
        "biggest_day": {"date": big.isoformat(), "plays": most,
                        "tracks": _tracks(conn, Counter(r["track_id"] for dt, r, _ in rows if dt.date() == big), 1)},
        "finds": _tracks(conn, fresh, 5) if has_past else [],
        "new_favourites": [{"artist": cred.name(k), "plays": n} for k, n in artists.most_common() if first_artist[k].year == year][:5] if has_past else [],
        "comebacks": _tracks(conn, returned, 5),
        "eras": [{k: e[k] for k in ("start", "end", "title", "current")} for e in eras.eras(conn)[::-1] if e["start"] <= span[1] and e["end"] >= span[0]],
        "memories": [dict(r) for r in conn.execute(
            """SELECT memory_id, title, kind, COALESCE(month, substr(memory_date, 1, 7)) AS month FROM memories
               WHERE COALESCE(month, substr(memory_date, 1, 7)) BETWEEN ? AND ? ORDER BY month, title""", span)],
    }
