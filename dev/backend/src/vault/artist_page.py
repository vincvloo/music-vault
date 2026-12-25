"""Your story with one artist: how it began, its peaks, the songs and memories that stay."""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from datetime import datetime

from . import eras, metrics, songs, styles
from .credits import compact
from .looking_back import _join, _month
from .normalize import artist_slug

AWAY_DAYS = 180
FORGOTTEN_DAYS = 365


def _ranks(plays: dict[str, list], keys: dict[str, tuple]) -> tuple[Counter, dict[str, Counter]]:
    total: Counter = Counter()
    years: dict[str, Counter] = defaultdict(Counter)
    for month, rows in plays.items():
        for _, r in rows:
            for k in keys[r["track_id"]]:
                total[k] += 1
                years[month[:4]][k] += 1
    return total, years


def _rank(counts: Counter, key: str) -> int:
    return 1 + sum(n > counts[key] for n in counts.values())


def page(conn: sqlite3.Connection, name: str, now: datetime | None = None) -> dict:
    key = compact(name)
    plays, keys, cred = eras._load(conn)
    ids = [r[0] for r in conn.execute("SELECT track_id FROM track_artists WHERE artist_compact = ?", (key,))] if key else []
    ids += [t for t, a in conn.execute("SELECT track_id, artist FROM tracks") if key and compact(a) == key]
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise KeyError(name)
    now = now or datetime.now(metrics._tz(conn))
    rows = [(dt, r) for m in sorted(plays) for dt, r in plays[m] if key in keys[r["track_id"]]]
    counts = Counter(r["track_id"] for _, r in rows)
    ordered = sorted(ids, key=lambda t: -counts[t])
    known = {t["track_id"]: t for t in songs.details(conn, ordered)}
    artist = cred.name(key)
    total, years = _ranks(plays, keys)

    months = Counter(dt.strftime("%Y-%m") for dt, _ in rows)
    last: dict[str, datetime] = {r["track_id"]: dt for dt, r in rows}
    out_years = [{"year": int(y), "plays": c[key], "rank": _rank(c, key)} for y, c in sorted(years.items()) if c[key]]
    story: list[str] = []
    peak = None
    if rows:
        first_dt, first = rows[0]
        story.append(f"It began in {_month(first_dt.strftime('%Y-%m'))} with “{first['title']}”.")
        m = max(months, key=lambda x: (months[x], x))
        peak = {"month": m, "plays": months[m], "pct": round(100 * months[m] / len(plays[m]))}
        if months[m] >= 5:
            story.append(f"Your biggest month together was {_month(m)}: {months[m]} plays, {peak['pct']} % of everything you played.")
        tops = [str(y["year"]) for y in out_years if y["rank"] == 1]
        if tops:
            story.append(f"Your most played artist of {_join(tops)}.")
        gap, back = max(((b[0] - a[0], i + 1) for i, (a, b) in enumerate(zip(rows, rows[1:], strict=False))), default=(None, 0),
                        key=lambda x: x[0])
        if gap and gap.days >= AWAY_DAYS:
            story.append(f"You were apart for {round(gap.days / 30.4)} months, until “{rows[back][1]['title']}” "
                         f"brought you back in {_month(rows[back][0].strftime('%Y-%m'))}.")
        silent = (now - rows[-1][0]).days
        if silent >= AWAY_DAYS:
            story.append(f"You haven't played {artist} for {round(silent / 30.4)} months.")

    together = Counter(k for t in ids for k in keys.get(t, ()) if k != key)
    memories: dict[str, dict] = {}
    mine = set(ids)
    for r in conn.execute("""SELECT m.memory_id, m.title, m.kind, tm.track_id FROM track_memories tm
                             JOIN memories m USING (memory_id) ORDER BY m.title"""):
        if r["track_id"] in mine:
            memories.setdefault(r["memory_id"], {"memory_id": r["memory_id"], "title": r["title"], "kind": r["kind"], "songs": 0})["songs"] += 1
    country = conn.execute(f"SELECT country FROM tracks WHERE country IS NOT NULL AND track_id IN ({','.join('?' * min(len(ids), 500))}) "
                           "GROUP BY country ORDER BY COUNT(*) DESC LIMIT 1", ids[:500]).fetchone()
    ms = sum(r["ms_played"] or r["ms_estimated"] or 0 for _, r in rows)
    return {
        "artist": artist, "plays": len(rows), "hours": round(ms / 3_600_000, 1), "songs": len(ids),
        "songs_played": len(counts), "loved": sum(1 for t in known.values() if t["loved"]),
        "rank": _rank(total, key) if rows else None,
        "first_played": rows[0][0].date().isoformat() if rows else None, "last_played": rows[-1][0].date().isoformat() if rows else None,
        "story": story, "peak": peak, "years": out_years,
        "months": [{"month": m, "plays": months[m]} for m in eras._calendar(min(months), max(plays))] if months else [],
        "tracks": [known[t] for t in ordered[:100]],
        "forgotten": [known[t] for t in ordered if counts[t] >= 3 and (now - last[t]).days >= FORGOTTEN_DAYS][:5],
        "with": [{"artist": cred.name(k), "songs": n} for k, n in together.most_common(8)],
        "memories": sorted(memories.values(), key=lambda m: (-m["songs"], m["title"]))[:12],
        "styles": styles.artist_styles(conn, artist_slug(artist))[0][:6], "country": country[0] if country else None,
    }
