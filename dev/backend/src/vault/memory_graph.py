"""Memories grouped together.

Two kinds of relation:
- "part of" (stored in memory_links): Lofoten is part of Norway, so Lofoten's songs also count
  for Norway. Only between places, events, periods and "other": a person is never part of
  something, and nothing is part of a person.
- "related" (computed, never stored): memories that share songs. A person's places are the
  places whose songs they appear in, so they update by themselves when songs are tagged.
"""

from __future__ import annotations

import sqlite3

KINDS = ("place", "person", "event", "period", "other")
SUGGEST_MIN_SHARE = 0.8      # child shares at least 80 % of its songs with the parent
SUGGEST_MIN_SONGS = 2


class LinkError(ValueError):
    pass


def _kind(conn: sqlite3.Connection, memory_id: str) -> str:
    row = conn.execute("SELECT kind FROM memories WHERE memory_id = ?", (memory_id,)).fetchone()
    if row is None:
        raise LinkError("Memory not found")
    return row[0]


def descendants(conn: sqlite3.Connection, memory_id: str) -> set[str]:
    rows = conn.execute(
        """WITH RECURSIVE d(id) AS (
               SELECT child_id FROM memory_links WHERE parent_id = ?
               UNION SELECT l.child_id FROM memory_links l JOIN d ON l.parent_id = d.id)
           SELECT id FROM d""", (memory_id,)).fetchall()
    return {r[0] for r in rows}


def ancestors(conn: sqlite3.Connection, memory_id: str) -> set[str]:
    rows = conn.execute(
        """WITH RECURSIVE a(id) AS (
               SELECT parent_id FROM memory_links WHERE child_id = ?
               UNION SELECT l.parent_id FROM memory_links l JOIN a ON l.child_id = a.id)
           SELECT id FROM a""", (memory_id,)).fetchall()
    return {r[0] for r in rows}


def check_link(conn: sqlite3.Connection, parent_id: str, child_id: str) -> None:
    if parent_id == child_id:
        raise LinkError("A memory can't be part of itself")
    if "person" in (_kind(conn, parent_id), _kind(conn, child_id)):
        raise LinkError("People aren't part of a place: their places come from the songs you share")
    if parent_id in descendants(conn, child_id):
        raise LinkError("That would make a loop: it's already inside this memory")


def add_link(conn: sqlite3.Connection, parent_id: str, child_id: str) -> None:
    check_link(conn, parent_id, child_id)
    conn.execute("INSERT OR IGNORE INTO memory_links(parent_id, child_id) VALUES (?, ?)", (parent_id, child_id))
    conn.execute("DELETE FROM memory_link_dismissed WHERE parent_id = ? AND child_id = ?", (parent_id, child_id))


def remove_link(conn: sqlite3.Connection, parent_id: str, child_id: str) -> None:
    conn.execute("DELETE FROM memory_links WHERE parent_id = ? AND child_id = ?", (parent_id, child_id))


def rollup_track_ids(conn: sqlite3.Connection, memory_id: str) -> dict[str, str]:
    """Songs of a memory and of everything inside it: {track_id: memory_id it comes from}.
    A song linked directly wins over the same song inherited from a sub-memory."""
    ids = [memory_id, *descendants(conn, memory_id)]
    out: dict[str, str] = {}
    q = ",".join("?" * len(ids))
    for tid, mid in conn.execute(f"SELECT track_id, memory_id FROM track_memories WHERE memory_id IN ({q})", ids):
        if tid not in out or mid == memory_id:
            out[tid] = mid
    return out


def rollup_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Number of distinct songs per memory, sub-memories included."""
    rows = conn.execute(
        """WITH RECURSIVE tree(root, id) AS (
               SELECT memory_id, memory_id FROM memories
               UNION SELECT tree.root, l.child_id FROM memory_links l JOIN tree ON l.parent_id = tree.id)
           SELECT tree.root, COUNT(DISTINCT tm.track_id) FROM tree
           JOIN track_memories tm ON tm.memory_id = tree.id GROUP BY tree.root""").fetchall()
    return {r[0]: r[1] for r in rows}


def related(conn: sqlite3.Connection, memory_id: str) -> list[dict]:
    """Other memories sharing songs with this one (sub-memories included), most shared first.
    Its own parents and sub-memories are left out: they're shown as such."""
    tracks = list(rollup_track_ids(conn, memory_id))
    if not tracks:
        return []
    skip = {memory_id, *descendants(conn, memory_id), *ancestors(conn, memory_id)}
    q = ",".join("?" * len(tracks))
    # Each other memory counts its sub-memories' songs too: Tereza in Lofoten is in Norway.
    rows = conn.execute(
        f"""WITH RECURSIVE tree(root, id) AS (
                SELECT memory_id, memory_id FROM memories
                UNION SELECT tree.root, l.child_id FROM memory_links l JOIN tree ON l.parent_id = tree.id)
            SELECT m.memory_id, m.title, m.kind, COUNT(DISTINCT tm.track_id) AS shared
            FROM tree JOIN track_memories tm ON tm.memory_id = tree.id JOIN memories m ON m.memory_id = tree.root
            WHERE tm.track_id IN ({q}) GROUP BY m.memory_id ORDER BY shared DESC, m.title""",
        tracks).fetchall()
    return [dict(r) for r in rows if r["memory_id"] not in skip]


def suggestions(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    """'Lofoten looks like part of Norway': the child's songs are almost all in the parent,
    which has more songs. Never involves a person; skips existing, looping and ignored pairs."""
    sizes = {r[0]: r[1] for r in conn.execute("SELECT memory_id, COUNT(*) FROM track_memories GROUP BY memory_id")}
    rows = conn.execute(
        """SELECT a.memory_id AS child_id, a.title AS child, b.memory_id AS parent_id, b.title AS parent,
                  COUNT(*) AS shared
           FROM track_memories ta
           JOIN track_memories tb ON tb.track_id = ta.track_id AND tb.memory_id <> ta.memory_id
           JOIN memories a ON a.memory_id = ta.memory_id
           JOIN memories b ON b.memory_id = tb.memory_id
           WHERE a.kind <> 'person' AND b.kind <> 'person'
             AND NOT EXISTS (SELECT 1 FROM memory_link_dismissed d
                             WHERE d.parent_id = b.memory_id AND d.child_id = a.memory_id)
           GROUP BY a.memory_id, b.memory_id""").fetchall()
    out = []
    for r in rows:
        child_n, parent_n = sizes.get(r["child_id"], 0), sizes.get(r["parent_id"], 0)
        if child_n < SUGGEST_MIN_SONGS or parent_n <= child_n or r["shared"] / child_n < SUGGEST_MIN_SHARE:
            continue
        if r["parent_id"] in ancestors(conn, r["child_id"]) or r["parent_id"] in descendants(conn, r["child_id"]):
            continue
        out.append({**dict(r), "child_songs": child_n, "parent_songs": parent_n})
    out.sort(key=lambda s: (-s["shared"], s["child"]))
    return out[:limit]


def dismiss(conn: sqlite3.Connection, parent_id: str, child_id: str) -> None:
    conn.execute("INSERT OR IGNORE INTO memory_link_dismissed(parent_id, child_id) VALUES (?, ?)",
                 (parent_id, child_id))
