"""Versions of one song: live, acoustic, remix, sped up, cover...

Two songs are versions of each other when they have the same artist and the same title once
"(Live at ...)" or "- Remix" is taken off. The same title by another artist is only suggested: usually it's
another song. Nothing is merged: every version keeps its own plays, love and memories.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict

from . import songs
from .cache import cached
from .credits import compact
from .normalize import _words, clean_title, slugify

# Label -> words that give it away inside brackets or after a dash. First match wins.
LABELS = {
    "Remix": {"remix", "mix", "rework", "bootleg", "mashup"},
    "Cover": {"cover", "covers", "reprise"},
    "Acoustic": {"acoustic", "acoustique", "akustik", "unplugged", "piano", "stripped"},
    "Live": {"live", "session", "sessions", "concert"},
    "Slowed or sped up": {"slowed", "sped", "speed", "nightcore", "reverb"},
    "Instrumental": {"instrumental", "karaoke"},
    "Orchestral": {"orchestral", "orchestra", "symphonic"},
    "Demo": {"demo"},
    "Edit": {"edit"},
    "Other version": {"version"},
}
_SEGMENT = re.compile(r"\s*[\(\[\{]([^\)\]\}]*)[\)\]\}]")
_DASH = re.compile(r"\s+[-–—]\s+")


def _label(text: str) -> str | None:
    words = _words(text)
    return next((label for label, signs in LABELS.items() if words & signs), None)


def split(title: str) -> tuple[str, str | None]:
    """('On verra bien', 'Live') for 'On verra bien (Live)'."""
    title = clean_title(title)[0]
    found: list[str] = []

    def take(m: re.Match[str]) -> str:
        label = _label(m.group(1))
        if label:
            found.append(label)
        return "" if label else m.group(0)

    base = _SEGMENT.sub(take, title)
    parts = _DASH.split(base)
    for i, part in enumerate(parts[1:], 1):
        if label := _label(part):
            found.append(label)
            base = " - ".join(parts[:i])
            break
    if not slugify(base):
        return title, None
    return base.strip(), found[0] if found else None


def _read(conn: sqlite3.Connection) -> dict:
    keys: dict[str, str] = {}
    titles: dict[str, list[str]] = defaultdict(list)
    info: dict[str, tuple] = {}
    for tid, artist, title in conn.execute("SELECT track_id, artist, title FROM tracks"):
        base, label = split(title)
        slug, who = slugify(base), compact(artist)
        info[tid] = (base, label, who, slug)
        keys[tid] = f"{who}::{slug}" if slug and who else f"={tid}"
        if slug:
            titles[slug].append(tid)
    own = dict(keys)
    for tid, same_as in conn.execute("SELECT track_id, same_as FROM version_choices"):
        if tid in keys:
            keys[tid] = own.get(same_as, f"={tid}") if same_as else f"={tid}"
    groups: dict[str, list[str]] = defaultdict(list)
    for tid, key in keys.items():
        groups[key].append(tid)
    return {"keys": keys, "groups": dict(groups), "titles": dict(titles), "info": info}


def _index(conn: sqlite3.Connection) -> dict:
    return cached(conn, ("versions",), lambda: _read(conn))


def _out(conn: sqlite3.Connection, ix: dict, ids: list[str]) -> list[dict]:
    rows = [{**t, "version": ix["info"][t["track_id"]][1] or "Original"} for t in songs.details(conn, ids)]
    return sorted(rows, key=lambda t: (t["version"] != "Original", -t["plays"], t["title"]))


def of(conn: sqlite3.Connection, track_id: str) -> dict:
    """The versions of this song (itself included), and other artists' songs with the same title."""
    ix = _index(conn)
    if track_id not in ix["keys"]:
        raise KeyError(track_id)
    group = ix["groups"][ix["keys"][track_id]]
    rows = _out(conn, ix, group)
    _, _, who, slug = ix["info"][track_id]
    others = [t for t in ix["titles"].get(slug, []) if t not in group and ix["info"][t][2] != who]
    chosen = {r[0] for r in conn.execute("SELECT track_id FROM version_choices")}
    return {"versions": rows if len(rows) > 1 else [], "plays": sum(t["plays"] for t in rows), "chosen": track_id in chosen,
            "same_title": sorted(_out(conn, ix, others[:50]), key=lambda t: (t["version"] != "Cover", -t["plays"]))[:5]}


def every(conn: sqlite3.Connection, limit: int = 50, offset: int = 0) -> dict:
    """Songs you know in more than one version, most played first."""
    ix = _index(conn)
    plays = Counter(dict(conn.execute(f"SELECT track_id, COUNT(*) FROM plays p WHERE {songs.COUNTED} GROUP BY track_id").fetchall()))
    groups = sorted((g for g in ix["groups"].values() if len(g) > 1), key=lambda g: (-sum(plays[t] for t in g), g[0]))
    out = []
    for g in groups[offset:offset + limit]:
        rows = _out(conn, ix, g)
        out.append({"title": ix["info"][rows[0]["track_id"]][0], "artist": rows[0]["artist"],
                    "plays": sum(t["plays"] for t in rows), "versions": rows})
    return {"count": len(groups), "groups": out}


def choose(conn: sqlite3.Connection, track_id: str, same_as: str | None = None, automatic: bool = False) -> None:
    """same_as: it's a version of that song. None: a song of its own. automatic: forget your choice."""
    ids = [t for t in (track_id, same_as) if t]
    if len(songs.details(conn, ids)) != len(ids) or track_id == same_as:
        raise KeyError(track_id)
    if automatic:
        conn.execute("DELETE FROM version_choices WHERE track_id = ?", (track_id,))
    else:
        if same_as:           # a song that was itself moved: go where it went
            row = conn.execute("SELECT same_as FROM version_choices WHERE track_id = ?", (same_as,)).fetchone()
            same_as = row[0] if row and row[0] and row[0] != track_id else same_as
            conn.execute("DELETE FROM version_choices WHERE track_id = ? AND (same_as IS NULL OR same_as = ?)", (same_as, track_id))
        conn.execute("INSERT INTO version_choices(track_id, same_as) VALUES (?, ?) "
                     "ON CONFLICT(track_id) DO UPDATE SET same_as = excluded.same_as", (track_id, same_as))
    conn.commit()
