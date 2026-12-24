"""Looking back: On this day, People and places, Time capsules and the Monthly letter.

All worked out from your plays and memories on this PC. No AI: memories never leave it.
"""

from __future__ import annotations

import json
import sqlite3
from calendar import month_name
from collections import Counter
from datetime import date, datetime, timedelta

from . import db, eras, memory_graph, metrics
from .board import GENRE_OTHER, _genre_mix, _tracks

STUCK_PLAYS = 5          # a song first heard on a day is worth telling if you played it this often since
AWAY_DAYS = 365          # a comeback: not played for this long before
ALSO_PLAYS, ALSO_SHARE = 4, 0.4


def _today(conn: sqlite3.Connection) -> date:
    return datetime.now(metrics._tz(conn)).date()


def _month(m: str) -> str:
    return f"{month_name[int(m[5:])]} {m[:4]}"


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


# ------------------------------------------------------------------ on this day
def on_this_day(conn: sqlite3.Connection, day: date | None = None) -> dict:
    """The same day and month in every past year: what you played, first heard and lived."""
    today = _today(conn)
    day = day or today
    tz = metrics._tz(conn)
    first: dict[str, date] = {}
    total: Counter = Counter()
    that_day: dict[int, Counter] = {}
    for r in metrics._rows(conn, metrics.Filters()):          # oldest first
        d = metrics._local(r["played_at_utc"], tz).date()
        total[r["track_id"]] += 1
        first.setdefault(r["track_id"], d)
        if (d.month, d.day) == (day.month, day.day) and d < today:
            that_day.setdefault(d.year, Counter())[r["track_id"]] += 1
    mems: dict[int, list[dict]] = {}
    around = []
    for m in conn.execute("SELECT memory_id, title, kind, memory_date, month FROM memories WHERE memory_date IS NOT NULL OR month IS NOT NULL"):
        ref = {"memory_id": m["memory_id"], "title": m["title"], "kind": m["kind"]}
        if m["memory_date"]:
            if m["memory_date"][5:10] == day.strftime("%m-%d") and m["memory_date"][:10] < today.isoformat():
                mems.setdefault(int(m["memory_date"][:4]), []).append(ref)
        elif m["month"][5:] == day.strftime("%m") and m["month"] < today.strftime("%Y-%m"):
            around.append({**ref, "month": m["month"]})
    years = []
    for y in sorted({*that_day, *mems}, reverse=True):
        songs = that_day.get(y, Counter())
        d = date(y, day.month, day.day)
        found = Counter({t: total[t] for t in songs if first[t] == d and total[t] >= STUCK_PLAYS})
        years.append({"year": y, "date": d.isoformat(), "years_ago": today.year - y, "plays": songs.total(),
                      "tracks": _tracks(conn, songs, 5), "first_heard": _tracks(conn, found, 3), "memories": mems.get(y, [])})
    return {"date": day.isoformat(), "today": day == today, "years": years,
            "month_memories": sorted(around, key=lambda m: m["month"], reverse=True)}


# ------------------------------------------------------------------ people and places
def _facts(conn, plays: dict[str, list], songs: set[str]) -> dict:
    """What your plays say about a memory's songs."""
    rows = [(m, dt, r) for m in sorted(plays) for dt, r in plays[m] if r["track_id"] in songs]
    months = Counter(m for m, _, _ in rows)
    peak = max(months, key=lambda m: (months[m], m)) if months else None
    return {"songs": len(songs), "plays": len(rows), "peak_month": peak, "peak_plays": months[peak] if peak else 0,
            "first_played": rows[0][1].date().isoformat() if rows else None,
            "last_played": rows[-1][1].date().isoformat() if rows else None,
            "genres": _genre_mix([r for _, _, r in rows]),
            "tracks": _tracks(conn, Counter(r["track_id"] for _, _, r in rows), 3), "_months": months}


def people_and_places(conn: sqlite3.Connection) -> list[dict]:
    plays, _, _ = eras._load(conn)
    out = []
    for m in conn.execute("""SELECT memory_id, title, kind, COALESCE(month, substr(memory_date, 1, 7)) AS month
                             FROM memories WHERE kind IN ('person', 'place')""").fetchall():
        songs = set(memory_graph.rollup_track_ids(conn, m["memory_id"]))
        facts = _facts(conn, plays, songs)
        facts.pop("_months")
        other = "place" if m["kind"] == "person" else "person"
        out.append({**dict(m), **facts,
                    "with": [r for r in memory_graph.related(conn, m["memory_id"]) if r["kind"] == other][:4]})
    return sorted(out, key=lambda m: (-m["plays"], m["title"]))


def story(conn: sqlite3.Connection, memory_id: str) -> dict:
    """One memory in your listening: its songs month by month, and songs from the same time you could link."""
    row = conn.execute("SELECT COALESCE(month, substr(memory_date, 1, 7)) AS month FROM memories WHERE memory_id = ?", (memory_id,)).fetchone()
    if row is None:
        raise KeyError(memory_id)
    plays, _, _ = eras._load(conn)
    songs = set(memory_graph.rollup_track_ids(conn, memory_id))
    facts = _facts(conn, plays, songs)
    months = facts.pop("_months")
    when = row["month"] or facts["peak_month"]
    then = Counter(r["track_id"] for _, r in plays.get(when, [])) if when else Counter()
    total = Counter(r["track_id"] for rows in plays.values() for _, r in rows)
    also = Counter({t: n for t, n in then.items() if t not in songs and n >= ALSO_PLAYS and n >= ALSO_SHARE * total[t]})
    return {**facts, "when": when, "dated": bool(row["month"]),
            "months": [{"month": m, "plays": months[m]} for m in eras._calendar(min(months), max(plays))] if months else [],
            "also_then": _tracks(conn, also, 5)}


# ------------------------------------------------------------------ time capsules
def _snapshot(conn: sqlite3.Connection, today: date) -> dict:
    plays, keys, cred = eras._load(conn)
    rows = [r for m in plays for dt, r in plays[m] if dt.date() > today - timedelta(days=30)]
    artists = Counter(k for r in rows for k in keys[r["track_id"]])
    return {"plays": len(rows), "genres": _genre_mix(rows),
            "artists": [{"artist": cred.name(k), "plays": n} for k, n in artists.most_common(5)],
            "tracks": [{k: t[k] for k in ("track_id", "artist", "title", "plays")}
                       for t in _tracks(conn, Counter(r["track_id"] for r in rows), 10)]}


def _capsule(conn: sqlite3.Connection, r: sqlite3.Row, today: date) -> dict:
    """A sealed capsule shows its title and dates only."""
    state = "opened" if r["opened_at_utc"] else "ready" if r["opens_on"] <= today.isoformat() else "sealed"
    out = {k: r[k] for k in ("capsule_id", "title", "opens_on", "created_at_utc", "opened_at_utc")} | {"state": state}
    if state == "opened":
        snap = json.loads(r["snapshot_json"])
        now = {t["track_id"]: t for t in _tracks(conn, Counter({t["track_id"]: t["plays"] for t in snap["tracks"]}), 10)}
        links = {"spotify_uri": None, "youtube_video_id": None, "search_fallback": ""}
        snap["tracks"] = [now.get(t["track_id"], {**t, **links, "track_id": None}) for t in snap["tracks"]]
        out |= {"message": r["message"], "snapshot": snap}
    return out


def capsules(conn: sqlite3.Connection) -> list[dict]:
    today = _today(conn)
    rows = [_capsule(conn, r, today) for r in conn.execute("SELECT * FROM capsules ORDER BY opens_on, created_at_utc")]
    return sorted(rows, key=lambda c: ("ready", "sealed", "opened").index(c["state"]))


def seal(conn: sqlite3.Connection, title: str, message: str, opens_on: date) -> str:
    today = _today(conn)
    if not title.strip():
        raise ValueError("Give it a title")
    if opens_on <= today:
        raise ValueError("Choose a date in the future")
    cid = db.new_id()
    conn.execute("INSERT INTO capsules(capsule_id, title, message, opens_on, snapshot_json, created_at_utc) VALUES (?, ?, ?, ?, ?, ?)",
                 (cid, title.strip(), message.strip(), opens_on.isoformat(), json.dumps(_snapshot(conn, today), ensure_ascii=False), db.utc_now()))
    conn.commit()
    return cid


def open_capsule(conn: sqlite3.Connection, capsule_id: str) -> dict:
    today = _today(conn)
    row = conn.execute("SELECT * FROM capsules WHERE capsule_id = ?", (capsule_id,)).fetchone()
    if row is None:
        raise KeyError(capsule_id)
    if row["opens_on"] > today.isoformat():
        raise ValueError("This capsule is still sealed")
    conn.execute("UPDATE capsules SET opened_at_utc = COALESCE(opened_at_utc, ?) WHERE capsule_id = ?", (db.utc_now(), capsule_id))
    conn.commit()
    return _capsule(conn, conn.execute("SELECT * FROM capsules WHERE capsule_id = ?", (capsule_id,)).fetchone(), today)


# ------------------------------------------------------------------ monthly letter
def letter_months(conn: sqlite3.Connection, today: date | None = None) -> list[str]:
    """Finished months with music, latest first."""
    tz = metrics._tz(conn)
    this = (today or _today(conn)).strftime("%Y-%m")
    months = {metrics._local(r[0], tz).strftime("%Y-%m") for r in conn.execute("SELECT played_at_utc FROM plays")}
    return sorted((m for m in months if m < this), reverse=True)


def letter(conn: sqlite3.Connection, month: str | None = None, today: date | None = None) -> dict | None:
    months = letter_months(conn, today)
    if month is None and not months:
        return None
    month = month or months[0]
    if month not in months:
        raise KeyError(month)
    plays, keys, cred = eras._load(conn)
    rows = plays[month]
    songs = Counter(r["track_id"] for _, r in rows)
    artists = Counter(k for _, r in rows for k in keys[r["track_id"]])
    last_before: dict[str, datetime] = {}
    for m in sorted(plays):
        if m < month:
            for dt, r in plays[m]:
                last_before[r["track_id"]] = dt
    earlier = sorted(m for m in plays if m < month)
    name = _month(month)
    start = rows[0][0]

    def named(tracks: list[dict]) -> str:
        return _join([f"“{t['title']}” by {t['artist']}" for t in tracks])

    first = f"In {name} you pressed play {len(rows):,} {'time' if len(rows) == 1 else 'times'}, on {len(songs):,} different {'song' if len(songs) == 1 else 'songs'}."
    before = f"{int(month[:4]) - (month[5:] == '01')}-{(int(month[5:]) - 2) % 12 + 1:02d}"
    if before in plays:
        change = round(100 * (len(rows) - len(plays[before])) / len(plays[before]))
        first += (f" That's about as much as in {month_name[int(before[5:])]}." if abs(change) < 10 else
                  f" That's {abs(change):,} % {'more' if change > 0 else 'less'} than in {month_name[int(before[5:])]}.")
    text = [first]

    top = _tracks(conn, songs, 5)
    key, n = artists.most_common(1)[0]
    line = f"Your song of the month was {named(top[:1])}, played {top[0]['plays']} times." if top[0]["plays"] > 2 else "No song stood out: you kept moving."
    if n > 2:
        line += f" The artist you came back to most was {cred.name(key)}, with {n} plays."
    text.append(line)

    mix = {g["genre"]: g["pct"] for g in _genre_mix([r for _, r in rows])}
    past = [r for m in earlier[-12:] for _, r in plays[m] if r["primary_style"] not in GENRE_OTHER]
    if mix:
        lead = next(iter(mix))
        line = f"{lead} led the way with {mix[lead]} % of your music"
        if len(past) >= 50:
            usual = Counter(r["primary_style"] for r in past)
            was = {g: round(100 * usual[g] / len(past)) for g in mix}
            line += f" ({was[lead]} % over the year before)."
            up = max((g for g in mix if g != lead), key=lambda g: mix[g] - was[g], default=None)
            if up and mix[up] - was[up] >= 6:
                line += f" {up} took more room than usual: {mix[up]} %, up from {was[up]} %."
        else:
            line += "."
        text.append(line)

    fresh = Counter({t: n for t, n in songs.items() if t not in last_before})
    stuck = _tracks(conn, Counter({t: n for t, n in fresh.items() if n >= 3}), 5)
    if earlier and fresh:
        line = f"{len(fresh):,} of those songs {'was' if len(fresh) == 1 else 'were'} new to you."
        if stuck:
            line += f" {'The one' if len(stuck) == 1 else 'The ones'} that stuck: {named(stuck[:3])}."
        text.append(line)

    back = _tracks(conn, Counter({t: n for t, n in songs.items() if n >= 2 and t in last_before
                                  and (start - last_before[t]).days >= AWAY_DAYS}), 5)
    if back:
        text.append(f"Some songs came back after a long time away. You hadn't played {named(back[:1])} since {_month(last_before[back[0]['track_id']].strftime('%Y-%m'))}.")

    days = Counter(dt.date() for dt, _ in rows)
    day, most = max(days.items(), key=lambda x: (x[1], x[0]))
    if most >= 15:
        text.append(f"Your biggest day was {day.day} {month_name[day.month]}, with {most} plays. In all, there was music on {len(days)} {'day' if len(days) == 1 else 'days'}.")

    memories, heard = [], []
    linked: dict[str, set[str]] = {}
    for tid, mid in conn.execute("SELECT track_id, memory_id FROM track_memories"):
        linked.setdefault(mid, set()).add(tid)
    for m in conn.execute("SELECT memory_id, title, kind, COALESCE(month, substr(memory_date, 1, 7)) AS month FROM memories ORDER BY title"):
        ref = {"memory_id": m["memory_id"], "title": m["title"], "kind": m["kind"]}
        n = sum(songs[t] for t in linked.get(m["memory_id"], ()))
        if m["month"] == month:
            memories.append({**ref, "plays": n})
        elif n >= 3:
            heard.append({**ref, "plays": n})
    heard = sorted(heard, key=lambda m: -m["plays"])[:3]
    if memories:
        text.append(f"This was also the month of {_join([m['title'] for m in memories])}.")
    if heard:
        text.append(f"The songs you link to {_join([m['title'] for m in heard])} were with you again.")

    ago = f"{int(month[:4]) - 1}{month[4:]}"
    if ago in plays:
        old = _tracks(conn, Counter(r["track_id"] for _, r in plays[ago]), 1)[0]
        if old["plays"] > 2:
            text.append("A year earlier, your song of the month was " + ("the same one." if old["track_id"] == top[0]["track_id"] and top[0]["plays"] > 2 else f"{named([old])}."))
    return {"month": month, "months": months, "paragraphs": text, "tracks": top, "discoveries": stuck, "comebacks": back,
            "memories": memories + heard}
