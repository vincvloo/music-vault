"""One search for everything: artists, songs, memories, eras and your playlists. Accents and case don't matter."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter

from . import eras, songs
from .cache import cached
from .normalize import slugify


def _flat(text: str) -> str:
    return " " + slugify(text or "").replace("_", " ")


def _library(conn: sqlite3.Connection) -> dict:
    plays, keys, cred = eras._load(conn)
    counts = Counter(r["track_id"] for rows in plays.values() for _, r in rows)
    artists: Counter = Counter()
    tracks = []
    for tid, artist, title in conn.execute("SELECT track_id, artist, title FROM tracks").fetchall():
        mine = keys.get(tid) or cred.keys(tid, artist)
        for k in mine:
            artists[k] += counts[tid]
        names = " ".join([artist, *(cred.name(k) for k in mine[1:])])
        tracks.append((tid, _flat(title), _flat(names), counts[tid]))
    return {"tracks": tracks, "artists": [(cred.name(k), _flat(cred.name(k)), n) for k, n in artists.items() if k]}


def _score(words: list[str], whole: str, text: str) -> int:
    """0: no match. More when the text is, or starts with, what you typed."""
    if not all(w in text for w in words):
        return 0
    return 4 if text == whole else 3 if text.startswith(whole) else 2 if all(f" {w}" in text for w in words) else 1


def _best(rows: list[tuple], limit: int) -> list:
    return [x for *_, x in sorted((r for r in rows if r[0]), key=lambda r: (-r[0], -r[1], str(r[2])))[:limit]]


def find(conn: sqlite3.Connection, q: str, limit: int = 6) -> dict:
    whole = _flat(q)
    words = whole.split()
    out: dict = {"artists": [], "tracks": [], "memories": [], "eras": [], "playlists": []}
    if not words:
        return out
    lib = cached(conn, ("search",), lambda: _library(conn), through_changes=True)
    out["artists"] = _best([(_score(words, whole, flat), n, name, {"artist": name, "plays": n}) for name, flat, n in lib["artists"]], limit)
    found = _best([(max(_score(words, whole, title), min(3, _score(words, whole, who)), min(1, _score(words, whole, title + who))), n, tid, tid)
                   for tid, title, who, n in lib["tracks"]], limit)
    out["tracks"] = songs.details(conn, found)
    rows = []
    for m in conn.execute("SELECT memory_id, title, kind, people_json, place, period_label, notes FROM memories"):
        more = _flat(" ".join([m["title"], *json.loads(m["people_json"] or "[]"), m["place"] or "", m["period_label"] or "", m["notes"] or ""]))
        rows.append((max(_score(words, whole, _flat(m["title"])), min(1, _score(words, whole, more))), 0, m["title"],
                     {"memory_id": m["memory_id"], "title": m["title"], "kind": m["kind"]}))
    out["memories"] = _best(rows, limit)
    names = tuple(tuple(r) for r in conn.execute("SELECT * FROM era_names ORDER BY 1"))       # the only edit that shows here
    history = cached(conn, ("search eras", names), lambda: eras.eras(conn), through_changes=True)
    out["eras"] = _best([(_score(words, whole, _flat(e["title"])), e["plays"], e["start"], {k: e[k] for k in ("start", "end", "title", "current")})
                         for e in history], limit)
    out["playlists"] = _best([(_score(words, whole, _flat(p["title"])), 0, p["title"], dict(p))
                              for p in conn.execute("SELECT playlist_id, title FROM playlists")], limit)
    return out
