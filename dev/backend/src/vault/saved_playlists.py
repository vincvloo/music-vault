"""Playlists you keep: made from a ready-made list, an era, a memory, an artist or by hand, then yours to change."""

from __future__ import annotations

import sqlite3
from collections import Counter

from . import db, memory_graph, playlists, songs

MOST = 200            # songs taken from a source


def _touch(conn: sqlite3.Connection, playlist_id: str) -> None:
    if not conn.execute("UPDATE playlists SET updated_at_utc = ? WHERE playlist_id = ?", (db.utc_now(), playlist_id)).rowcount:
        raise KeyError(playlist_id)


def _write(conn: sqlite3.Connection, playlist_id: str, ids: list[str]) -> None:
    conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,))
    known = {t["track_id"] for t in songs.details(conn, ids)}
    conn.executemany("INSERT INTO playlist_tracks(playlist_id, track_id, position) VALUES (?, ?, ?)",
                     [(playlist_id, t, i) for i, t in enumerate(x for x in dict.fromkeys(ids) if x in known)])


def _ids(conn: sqlite3.Connection, playlist_id: str) -> list[str]:
    return [r[0] for r in conn.execute("SELECT track_id FROM playlist_tracks WHERE playlist_id = ? ORDER BY position", (playlist_id,))]


def from_source(conn: sqlite3.Connection, source: dict) -> list[str]:
    """The songs of an era, a memory, an artist or an open list, most played first (a list keeps its order)."""
    from . import eras
    kind = source.get("type")
    if kind == "list":
        f = playlists.Filters(source.get("genre"), source.get("sub"), source.get("decade"), source.get("country"), source.get("language"))
        p = playlists.playlist(conn, source.get("kind") or "all", f, source.get("sort"), source.get("track_id"), source.get("artist"), limit=MOST)
        return [t["track_id"] for t in p["tracks"]]
    plays, keys, _ = eras._load(conn)
    if kind == "era":
        era = next((e for e in eras.eras(conn) if e["start"] == source.get("start")), None)
        if era is None:
            raise KeyError("era")
        counts = Counter(r["track_id"] for m, rows in plays.items() if era["start"] <= m <= era["end"] for _, r in rows)
        return [t for t, _ in counts.most_common(50)]
    if kind == "memory":
        linked = memory_graph.rollup_track_ids(conn, source.get("memory_id") or "")
        counts = Counter(r["track_id"] for rows in plays.values() for _, r in rows if r["track_id"] in linked)
        return sorted(linked, key=lambda t: -counts[t])[:MOST]
    if kind == "artist":
        key = playlists.compact(source.get("artist") or "")
        counts = Counter(r["track_id"] for rows in plays.values() for _, r in rows if key and key in keys[r["track_id"]])
        return [t for t, _ in counts.most_common(50)]
    raise ValueError("Unknown source")


def every(conn: sqlite3.Connection, track_id: str | None = None) -> list[dict]:
    """Your playlists, last changed first; `has` says whether they hold this song."""
    out = []
    for p in conn.execute("SELECT * FROM playlists ORDER BY updated_at_utc DESC, title").fetchall():
        ids = _ids(conn, p["playlist_id"])
        out.append({**dict(p), "count": len(ids), "has": track_id in ids,
                    "preview": [f"{t['title']} — {t['artist']}" for t in songs.details(conn, ids[:3])]})
    return out


def one(conn: sqlite3.Connection, playlist_id: str) -> dict:
    row = conn.execute("SELECT * FROM playlists WHERE playlist_id = ?", (playlist_id,)).fetchone()
    if row is None:
        raise KeyError(playlist_id)
    return {**dict(row), "tracks": songs.details(conn, _ids(conn, playlist_id))}


def create(conn: sqlite3.Connection, title: str, track_ids: list[str] | None = None, source: dict | None = None) -> str:
    if not title.strip():
        raise ValueError("Give it a name")
    ids = from_source(conn, source) if source else track_ids or []
    if source and not ids:
        raise ValueError("There are no songs in it")
    pid, now = db.new_id(), db.utc_now()
    conn.execute("INSERT INTO playlists(playlist_id, title, created_at_utc, updated_at_utc) VALUES (?, ?, ?, ?)", (pid, title.strip(), now, now))
    _write(conn, pid, ids)
    conn.commit()
    return pid


def rename(conn: sqlite3.Connection, playlist_id: str, title: str) -> None:
    if not title.strip():
        raise ValueError("Give it a name")
    _touch(conn, playlist_id)
    conn.execute("UPDATE playlists SET title = ? WHERE playlist_id = ?", (title.strip(), playlist_id))
    conn.commit()


def reorder(conn: sqlite3.Connection, playlist_id: str, track_ids: list[str]) -> None:
    """The same songs in another order: one added meanwhile on another device stays, at the end."""
    _touch(conn, playlist_id)
    now = _ids(conn, playlist_id)
    _write(conn, playlist_id, [t for t in track_ids if t in now] + [t for t in now if t not in track_ids])
    conn.commit()


def add(conn: sqlite3.Connection, playlist_id: str, track_id: str) -> None:
    _touch(conn, playlist_id)
    _write(conn, playlist_id, [*_ids(conn, playlist_id), track_id])
    conn.commit()


def remove(conn: sqlite3.Connection, playlist_id: str, track_id: str) -> None:
    _touch(conn, playlist_id)
    conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ? AND track_id = ?", (playlist_id, track_id))
    conn.commit()


def delete(conn: sqlite3.Connection, playlist_id: str) -> None:
    conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,))
    conn.execute("DELETE FROM playlists WHERE playlist_id = ?", (playlist_id,))
    conn.commit()
