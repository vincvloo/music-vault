"""Moments worth a memory: times your listening says something was going on, asked one at a time.

  song     one song played again and again within a month
  artist   a month taken over by one artist
  day      a day with far more music than usual
  when     a place, event or period you wrote down without a date, whose songs point to a month

Found from your plays only. Each is asked once: answered or skipped, it never comes back.
"""

from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from datetime import timedelta

from . import db, eras, memory_graph
from .songs import details

SONG_PLAYS, SONG_DAYS = 8, 30
ARTIST_PLAYS, ARTIST_SHARE = 40, 0.3
DAY_PLAYS, DAY_TOP = 40, 0.985
WHEN_PLAYS = 5
SONGS_LINKED = 5


def _all(conn: sqlite3.Connection) -> list[dict]:
    plays, keys, cred = eras._load(conn)
    done = {r[0] for r in conn.execute("SELECT moment_key FROM moment_answers")}
    remembered = {r[0] for r in conn.execute("SELECT DISTINCT track_id FROM track_memories")}
    by_song: dict[str, list] = defaultdict(list)
    by_day: dict = defaultdict(Counter)
    found: dict[str, list[dict]] = {"song": [], "artist": [], "day": [], "when": []}
    for month in sorted(plays):
        rows = plays[month]
        artists = Counter(k for _, r in rows for k in keys[r["track_id"]])
        for dt, r in rows:
            by_song[r["track_id"]].append(dt)
            by_day[dt.date()][r["track_id"]] += 1
        for k, n in artists.most_common(1):
            if n >= ARTIST_PLAYS and n >= ARTIST_SHARE * len(rows):
                songs = Counter(r["track_id"] for _, r in rows if k in keys[r["track_id"]])
                found["artist"].append({"key": f"artist:{month}:{k}", "month": month, "plays": n, "artist": cred.name(k),
                                        "pct": round(100 * n / len(rows)), "songs": songs, "score": n / len(rows)})
    for tid, times in by_song.items():
        if tid in remembered or len(times) < SONG_PLAYS:
            continue
        best = first = at = 0
        for i, t in enumerate(times):            # the busiest 30 days
            while t - times[first] > timedelta(days=SONG_DAYS):
                first += 1
            if i - first + 1 > best:
                best, at = i - first + 1, first
        if best >= SONG_PLAYS and best >= len(times) / 2:
            month = Counter(t.strftime("%Y-%m") for t in times[at:at + best]).most_common(1)[0][0]
            found["song"].append({"key": f"song:{tid}", "month": month, "plays": best, "songs": Counter({tid: best}), "score": best})
    dated = {r[0] for r in conn.execute("SELECT memory_date FROM memories WHERE memory_date IS NOT NULL")}
    sizes = sorted(c.total() for c in by_day.values())
    much = max(DAY_PLAYS, sizes[int(len(sizes) * DAY_TOP)]) if sizes else DAY_PLAYS     # the rarest days
    for day, songs in by_day.items():
        if songs.total() >= much and day.isoformat() not in dated:
            found["day"].append({"key": f"day:{day}", "month": day.strftime("%Y-%m"), "date": day.isoformat(),
                                 "plays": songs.total(), "songs": songs, "score": songs.total()})
    linked: dict[str, list[str]] = defaultdict(list)
    for tid, mid in conn.execute("SELECT track_id, memory_id FROM track_memories"):
        linked[mid].append(tid)
    for m in conn.execute("""SELECT memory_id, title, kind FROM memories WHERE month IS NULL AND memory_date IS NULL
                             AND kind IN ('place', 'event', 'period') ORDER BY title"""):
        months = Counter(t.strftime("%Y-%m") for tid in linked[m["memory_id"]] for t in by_song.get(tid, []))
        if months.total() >= WHEN_PLAYS:
            month, n = max(months.items(), key=lambda x: (x[1], x[0]))
            songs = Counter({tid: len(by_song[tid]) for tid in linked[m["memory_id"]] if tid in by_song})
            found["when"].append({"key": f"when:{m['memory_id']}", "month": month, "plays": n, "title": m["title"],
                                  "memory_id": m["memory_id"], "songs": songs, "score": n})
    lists = [sorted((x | {"type": kind} for x in rows if x["key"] not in done), key=lambda x: (-x["score"], x["key"]))
             for kind, rows in found.items()]
    out = []                                     # one of each in turn
    for i in range(max(map(len, lists))):
        out += [rows[i] for rows in lists if i < len(rows)]
    return out


def moments(conn: sqlite3.Connection, limit: int = 10) -> dict:
    rows = _all(conn)
    out = []
    for m in rows[:limit]:
        songs = m["songs"].most_common(SONGS_LINKED)
        q = ",".join("?" * len(songs))
        info = {r["track_id"]: dict(r) for r in conn.execute(
            f"""SELECT track_id, artist, title, spotify_uri, youtube_video_id, search_fallback
                FROM tracks WHERE track_id IN ({q})""", [t for t, _ in songs])}
        out.append({k: v for k, v in m.items() if k not in ("songs", "score")}
                   | {"tracks": [{**info[t], "plays": n} for t, n in songs]})
    return {"count": len(rows), "moments": out}


def answer(conn: sqlite3.Connection, key: str, *, skip: bool = False, memory_id: str | None = None, title: str = "",
           kind: str = "other", notes: str = "", month: str | None = None) -> str | None:
    """Save your answer. Returns the memory it went to (None when skipped)."""
    m = next((x for x in _all(conn) if x["key"] == key), None)
    if m is None:
        raise KeyError(key)
    now = db.utc_now()
    if skip:
        memory_id = None
    elif m["type"] == "when":
        if not month:
            raise ValueError("Choose a month")
        memory_id = m["memory_id"]
        conn.execute("UPDATE memories SET month = ?, updated_at_utc = ? WHERE memory_id = ?", (month, now, memory_id))
    else:
        if memory_id:
            if not conn.execute("SELECT 1 FROM memories WHERE memory_id = ?", (memory_id,)).fetchone():
                raise ValueError("That memory doesn't exist any more")
            conn.execute("UPDATE memories SET updated_at_utc = ? WHERE memory_id = ?", (now, memory_id))
        else:
            if not title.strip():
                raise ValueError("Give it a title")
            memory_id = db.new_id()
            conn.execute(
                """INSERT INTO memories(memory_id, title, kind, month, memory_date, notes, created_at_utc, updated_at_utc)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (memory_id, title.strip(), kind, m["month"], m.get("date"), notes.strip(), now, now))
        conn.executemany("INSERT OR IGNORE INTO track_memories(track_id, memory_id) VALUES (?, ?)",
                         [(t, memory_id) for t, _ in m["songs"].most_common(SONGS_LINKED)])
    conn.execute("INSERT INTO moment_answers(moment_key, memory_id, answered_at_utc) VALUES (?, ?, ?)", (key, memory_id, now))
    conn.commit()
    return memory_id


# ------------------------------------------------------------------ memories without a date
def undated(conn: sqlite3.Connection) -> list[dict]:
    """Memories that could have a date and don't, with the months their songs point to. People don't need one."""
    plays, _, _ = eras._load(conn)
    done = {r[0] for r in conn.execute("SELECT moment_key FROM moment_answers")}
    by_song: dict[str, Counter] = defaultdict(Counter)
    for month, rows in plays.items():
        for _, r in rows:
            by_song[r["track_id"]][month] += 1
    out = []
    for m in conn.execute("""SELECT memory_id, title, kind, place, period_label, notes FROM memories
                             WHERE month IS NULL AND memory_date IS NULL AND kind != 'person' ORDER BY title""").fetchall():
        if f"when:{m['memory_id']}" in done:
            continue
        ids = memory_graph.rollup_track_ids(conn, m["memory_id"])
        months: Counter = Counter()
        for t in ids:
            months.update(by_song.get(t, {}))
        songs = sorted(ids, key=lambda t: -by_song[t].total() if t in by_song else 0)[:3]
        out.append({**dict(m), "songs": len(ids), "tracks": details(conn, songs),
                    "guesses": [{"month": k, "plays": n} for k, n in sorted(months.items(), key=lambda x: (-x[1], x[0]))[:3] if n >= 2]})
    return sorted(out, key=lambda m: (-sum(g["plays"] for g in m["guesses"]), m["title"]))


def settle_date(conn: sqlite3.Connection, memory_id: str, month: str | None) -> None:
    """Give a memory its month, or say it has none: either way it isn't asked again."""
    now = db.utc_now()
    if not conn.execute("UPDATE memories SET month = COALESCE(?, month), updated_at_utc = ? WHERE memory_id = ?", (month, now, memory_id)).rowcount:
        raise KeyError(memory_id)
    conn.execute("INSERT OR REPLACE INTO moment_answers(moment_key, memory_id, answered_at_utc) VALUES (?, ?, ?)",
                 (f"when:{memory_id}", memory_id if month else None, now))
    conn.commit()
