"""Your eras: your history cut into chapters where your taste shifts, described without any AI, so
memories stay on this PC.

Each month becomes a mix of its genres and artists. The cut minimises how much months differ inside
a chapter, plus a fixed price per chapter (so a chapter must be worth it). Months are weighted by how
much you listened: a quiet month doesn't make a chapter on its own.

Everything is computed on demand. Only names you give are stored; naming a chapter also fixes its
months, so later plays or new styles don't move it.
"""

from __future__ import annotations

import math
import re
import sqlite3
from collections import Counter, defaultdict

from . import db, metrics
from .cache import cached
from .credits import Credits

UNKNOWN = {None, "Other", "unclassified"}
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
MIN_MONTHS = 2
PRICE = 0.014         # of the whole history's variation: lower gives more chapters
ARTISTS = 80          # artists that count in the mix
SEASONS = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
           6: "summer", 7: "summer", 8: "summer", 9: "autumn", 10: "autumn", 11: "autumn"}


def next_month(m: str, n: int = 1) -> str:
    i = int(m[:4]) * 12 + int(m[5:]) - 1 + n
    return f"{i // 12:04d}-{i % 12 + 1:02d}"


def _calendar(first: str, last: str) -> list[str]:
    out = [first]
    while out[-1] < last:
        out.append(next_month(out[-1]))
    return out


# ---------------------------------------------------------------- cutting
def _vectors(plays: dict[str, list], months: list[str], keys: dict[str, tuple]) -> dict[str, tuple[float, dict]]:
    """month -> (weight, mix). Square roots of shares: a jump from 0 to 10 % matters more than 50 to 60 %."""
    top = {a for a, _ in Counter(k for rows in plays.values() for _, r in rows for k in keys[r["track_id"]]).most_common(ARTISTS)}
    out = {}
    for m in months:
        rows = plays.get(m, [])
        genres = Counter(r["primary_style"] for _, r in rows if r["primary_style"] not in UNKNOWN)
        artists = Counter(k for _, r in rows for k in keys[r["track_id"]] if k in top)
        mix = {("g", g): math.sqrt(n / genres.total()) for g, n in genres.items()}
        mix |= {("a", a): math.sqrt(0.5 * n / max(len(rows), 1)) for a, n in artists.items()}
        out[m] = (math.sqrt(genres.total()), mix)
    return out


def _cut(months: list[str], vectors: dict[str, tuple[float, dict]], price: float) -> list[tuple[str, str]]:
    """The best split of these months: least variation inside chapters plus a price for each."""
    n = len(months)
    if n < 2 * MIN_MONTHS:
        return [(months[0], months[-1])] if months else []
    # Variation of i..j = sum w|x|² - |sum wx|² / sum w, from running sums.
    cost = [[0.0] * n for _ in range(n)]
    for i in range(n):
        w = sq = norm = 0.0
        total: dict = defaultdict(float)
        for j in range(i, n):
            weight, mix = vectors[months[j]]
            for k, v in mix.items():
                old = total[k]
                total[k] = old + weight * v
                norm += total[k] ** 2 - old ** 2
                sq += weight * v * v
            w += weight
            cost[i][j] = sq - norm / w if w else 0.0
    best = [0.0] + [math.inf] * n
    back = [0] * (n + 1)
    for j in range(MIN_MONTHS, n + 1):
        for i in range(0, j - MIN_MONTHS + 1):
            c = best[i] + cost[i][j - 1] + price
            if c < best[j]:
                best[j], back[j] = c, i
    out = []
    j = n
    while j > 0:
        out.append((months[back[j]], months[j - 1]))
        j = back[j]
    return out[::-1]


def _variation(months: list[str], vectors: dict) -> float:
    w = sum(vectors[m][0] for m in months)
    if not w:
        return 0.0
    total: dict = defaultdict(float)
    for m in months:
        for k, v in vectors[m][1].items():
            total[k] += vectors[m][0] * v
    return sum(vectors[m][0] * v * v for m in months for v in vectors[m][1].values()) - sum(v * v for v in total.values()) / w


def split(plays: dict[str, list], keys: dict[str, tuple], named: list[dict]) -> list[tuple[str, str, str | None]]:
    """[(first month, last month, your title)], oldest first. Named eras keep their months."""
    if not plays:
        return []
    months = _calendar(min(plays), max(plays))
    vectors = _vectors(plays, months, keys)
    price = PRICE * _variation(months, vectors)
    out: list[tuple[str, str, str | None]] = []
    at = months[0]
    for n in sorted(named, key=lambda n: n["start_month"]):
        start, end = max(n["start_month"], months[0]), n["end_month"]
        if start < at or start > months[-1]:
            continue
        if start > at:
            out += [(a, b, None) for a, b in _cut(_calendar(at, next_month(start, -1)), vectors, price)]
        if end is None:          # it was still going on: it ends where your taste shifts next
            following = [x["start_month"] for x in named if x["start_month"] > start]
            last = next_month(min(following), -1) if following else months[-1]
            parts = _cut(_calendar(start, last), vectors, price)
            out.append((*parts[0], n["title"]))
            out += [(a, b, None) for a, b in parts[1:]]
            at = next_month(last)
        else:
            end = min(end, months[-1])
            out.append((start, end, n["title"]))
            at = next_month(end)
    if at <= months[-1]:
        out += [(a, b, None) for a, b in _cut(_calendar(at, months[-1]), vectors, price)]
    return out


# ---------------------------------------------------------------- describing
def _shares(genres: Counter) -> dict[str, float]:
    return {g: n / genres.total() for g, n in genres.items()} if genres else {}


def _distinctive(mix: dict[str, float], usual: dict[str, float]) -> list[str]:
    """Genres that set this era apart: a real share, and clearly more than usual."""
    lift = {g: s * math.log(s / usual[g]) for g, s in mix.items() if s >= 0.12 and s >= 1.3 * usual[g]}
    return sorted(lift, key=lambda g: -lift[g])


def _title(era_months: list[str], artist: tuple[str, float] | None, special: list[str],
           mix: dict[str, float], before: dict | None) -> str:
    seasons = {SEASONS[int(m[5:])] for m in era_months}
    when = seasons.pop() if len(seasons) == 1 else None
    if artist and artist[1] >= 0.12:
        return f"The {artist[0]} {when or 'days'}"
    lead = (special or sorted(mix, key=lambda g: -mix[g]))[:2]
    if not lead:
        return f"A quiet {when}" if when else "Quiet months"
    if len(lead) == 2 and special and mix[lead[0]] < 0.45:
        return f"{lead[0]} and {lead[1]}"
    article = "An" if lead[0][0] in "AEIOU" else "A"
    if when:
        return f"{article} {lead[0]} {when}"
    if before and not special and mix[lead[0]] >= before.get(lead[0], 0) + 0.1:
        return f"Back to {lead[0]}"
    return f"Mostly {lead[0]}" if mix[lead[0]] >= 0.4 else f"Turning to {lead[0]}" if special else "A bit of everything"


def _summary(special: list[str], mix: dict, usual: dict, before: dict | None, new_pct: int, usual_new: int, per_month: int, usual_per_month: int) -> list[str]:
    pct = lambda x: f"{round(100 * x)} %"  # noqa: E731
    out = []
    if special:
        out.append(" and ".join(f"{g} was {pct(mix[g])} of your music (usually {pct(usual[g])})" for g in special[:2]) + ".")
    if before:
        moves = sorted(((mix.get(g, 0) - before.get(g, 0), g) for g in {*mix, *before}), key=lambda x: x[0])
        down, up = moves[0], moves[-1]
        parts = [f"{g} {word} from {pct(before.get(g, 0))} to {pct(mix.get(g, 0))}"
                 for (d, g), word in ((up, "rose"), (down, "fell")) if abs(d) >= 0.08 and g not in special[:2]]
        if parts:
            out.append("Compared with the era before, " + " and ".join(parts) + ".")
    if per_month >= 1.5 * usual_per_month:
        out.append(f"You listened a lot: {per_month} plays a month, usually {usual_per_month}.")
    elif per_month <= 0.6 * usual_per_month:
        out.append(f"A quieter time: {per_month} plays a month, usually {usual_per_month}.")
    if before is None:
        return out               # the very first songs are all new
    if new_pct >= usual_new + 8:
        out.append(f"A time of discovery: {new_pct} % of the songs were new to you, usually {usual_new} %.")
    elif new_pct <= usual_new - 12:
        out.append(f"Fewer discoveries: {new_pct} % of the songs were new to you, usually {usual_new} %.")
    return out


def _memories(conn: sqlite3.Connection, start: str, end: str, in_era: Counter, overall: Counter) -> list[dict]:
    """Memories dated in this era, then those whose songs you mostly played then."""
    dated, linked = [], []
    songs: dict[str, list[str]] = defaultdict(list)
    for tid, mid in conn.execute("SELECT track_id, memory_id FROM track_memories"):
        songs[mid].append(tid)
    for m in conn.execute("SELECT memory_id, title, kind, COALESCE(month, substr(memory_date, 1, 7)) AS month FROM memories"):
        row = {"memory_id": m["memory_id"], "title": m["title"], "kind": m["kind"]}
        if m["month"]:
            if start <= m["month"] <= end:
                dated.append({**row, "month": m["month"], "plays": 0})
            continue
        plays, total = (sum(c[t] for t in songs[m["memory_id"]]) for c in (in_era, overall))
        if plays >= 5 and plays >= 0.4 * total:
            linked.append({**row, "month": None, "plays": plays})
    return sorted(dated, key=lambda m: m["month"]) + sorted(linked, key=lambda m: -m["plays"])[:6]


def _load(conn: sqlite3.Connection) -> tuple[dict[str, list], dict[str, tuple], Credits]:
    """Every play by month with its local time, every song's artists. Shared: don't change them."""
    return cached(conn, ("history",), lambda: _read(conn))


def _read(conn: sqlite3.Connection) -> tuple[dict[str, list], dict[str, tuple], Credits]:
    tz = metrics._tz(conn)
    cred = Credits(conn)
    plays: dict[str, list] = defaultdict(list)
    keys: dict[str, tuple] = {}
    for r in metrics._rows(conn, metrics.Filters()):
        dt = metrics._local(r["played_at_utc"], tz)
        plays[dt.strftime("%Y-%m")].append((dt, r))
        if r["track_id"] not in keys:
            keys[r["track_id"]] = tuple(cred.keys(r["track_id"], r["artist"]))
    return dict(plays), keys, cred


def eras(conn: sqlite3.Connection) -> list[dict]:
    """Every era, latest first."""
    plays, keys, cred = _load(conn)
    named = [dict(r) for r in conn.execute("SELECT * FROM era_names")]
    parts = split(plays, keys, named)
    everything = [r for rows in plays.values() for _, r in rows]
    overall = Counter(r["track_id"] for r in everything)
    usual = _shares(Counter(r["primary_style"] for r in everything if r["primary_style"] not in UNKNOWN))
    usual_per_month = round(len(everything) / max(len(_calendar(min(plays), max(plays))), 1)) if plays else 0
    first_month: dict[str, str] = {}
    for m in sorted(plays):
        for _, r in plays[m]:
            first_month.setdefault(r["track_id"], m)
    info = {r["track_id"]: dict(r) for r in conn.execute(
        """SELECT t.track_id, t.artist, t.title, t.spotify_uri, t.youtube_video_id, t.search_fallback,
                  COALESCE(l.is_loved, 0) AS loved FROM tracks t LEFT JOIN track_love l USING (track_id)""")}
    out, before = [], None
    # How many of a chapter's songs are usually new, leaving out the first one (all new).
    later = [({r["track_id"] for m in _calendar(a, b) for _, r in plays.get(m, [])}, a) for a, b, _ in parts[1:]]
    usual_new = round(100 * sum(first_month[t] >= a for songs, a in later for t in songs) / max(sum(len(x) for x, _ in later), 1))
    for start, end, title in parts:
        months = _calendar(start, end)
        rows = [r for m in months for _, r in plays.get(m, [])]
        count = Counter(r["track_id"] for r in rows)
        mix = _shares(Counter(r["primary_style"] for r in rows if r["primary_style"] not in UNKNOWN))
        artists = Counter(k for r in rows for k in keys[r["track_id"]])
        # A song belongs to an era when you played it a lot then, and mostly then.
        key_songs = sorted(count, key=lambda t: (-count[t] * count[t] / overall[t], t))
        new = sum(1 for t in count if first_month[t] >= start)
        top = artists.most_common(5)
        special = _distinctive(mix, usual)
        new_pct = round(100 * new / len(count)) if count else 0
        lead = (cred.name(top[0][0]), top[0][1] / len(rows)) if top else None
        auto = _title(months, lead, special, mix, before)
        out.append({
            "start": start, "end": end, "current": end == max(plays), "title": title or auto, "auto_title": auto,
            "named": title is not None, "months": len(months), "plays": len(rows), "songs": len(count), "new_songs": new,
            "genres": [{"genre": g, "pct": round(100 * s), "usual_pct": round(100 * usual[g])}
                       for g, s in sorted(mix.items(), key=lambda x: -x[1])[:5]],
            "artists": [{"artist": cred.name(k), "plays": n} for k, n in top],
            "tracks": [{**info[t], "plays": count[t]} for t in key_songs[:50]],
            "summary": _summary(special, mix, usual, before, new_pct, usual_new, round(len(rows) / len(months)), usual_per_month),
            "memories": _memories(conn, start, end, count, overall),
        })
        before = mix or before
    return out[::-1]


def rename(conn: sqlite3.Connection, start: str, title: str) -> None:
    """Name an era (and fix its months), or with an empty title give it back to the vault."""
    if not title.strip():
        conn.execute("DELETE FROM era_names WHERE start_month = ?", (start,))
    else:
        plays, keys, _ = _load(conn)
        named = [dict(r) for r in conn.execute("SELECT * FROM era_names")]
        era = next((e for e in split(plays, keys, named) if e[0] == start), None)
        if era is None:
            raise KeyError(start)
        end = None if era[1] == max(plays) else era[1]
        conn.execute("INSERT OR REPLACE INTO era_names(start_month, end_month, title, updated_at_utc) VALUES (?, ?, ?, ?)",
                     (start, end, " ".join(title.split())[:80], db.utc_now()))
    conn.commit()
