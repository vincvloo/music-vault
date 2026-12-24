"""Who a track is by: its main artist (tracks.artist) and the artists featured on it.

Sources of featured artists:
- "feat. X", "ft. X", "featuring X", "(with X)" in a title or an artist name;
- collaborations written into the artist name, e.g. "BABYMETAL x @ElectricCallboy" or
  "Lomepal & Orelsan": the first artist becomes the main one, the others are featured;
- ListenBrainz's own list of artists (Spotify plays).

A collaboration is only split when it's safe: the whole name isn't itself an artist (a band
such as "Simon & Garfunkel" or "Bigflo & Oli", known from MusicBrainz or from several tracks)
and at least one part is an artist already in the vault. In stats every artist of a track
gets the play.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from functools import lru_cache

from . import styles
from .matching import merge_tracks
from .normalize import artist_slug, canonical_key, clean_spaces, clean_title

# Separators that join artists. "x", "×", "vs", "feat." mean a collaboration (unless MusicBrainz
# knows the whole name as one artist); "&", ",", "with" also appear in band names ("Bigflo & Oli",
# "Sleeping With Sirens"), so they need more care (see split_collaboration).
_STRONG = r"\s+(?:x|×|vs\.?|feat\.?|ft\.?|featuring)\s+"
_WEAK = r"\s+&\s+|\s*,\s+|\s+with\s+"
SPLIT = re.compile(f"{_STRONG}|{_WEAK}", re.IGNORECASE)
STRONG = re.compile(_STRONG, re.IGNORECASE)
FEAT_IN_BRACKETS = re.compile(r"[\(\[]\s*(?:feat|ft|featuring|with)\b\.?\s+([^\)\]]+)[\)\]]", re.IGNORECASE)
FEAT_TRAILING = re.compile(r"\s(?:feat|ft|featuring)\b\.?\s+(.+)$", re.IGNORECASE)
NAME_SPLIT = re.compile(r"\s*,\s*|\s+&\s+|\s+(?:x|×|and|et)\s+", re.IGNORECASE)
BAND_MIN_TRACKS = 3
# A group and its members: "AREA21 (@MartinGarrix & @Maejor)", "Inpatient (Ren x Chris Webby)"
GROUP_WITH_MEMBERS = re.compile(r"^([^()]+?)\s*\(([^()]+(?:\s+(?:x|×|&)\s+|,\s*)[^()]+)\)$", re.IGNORECASE)
NOT_A_NAME = {"jr", "sr", "ii", "iii"}


@lru_cache(maxsize=50_000)
def compact(name: str) -> str:
    """One key for every spelling of an artist ("OrelSan" = "Orelsan", "@ElectricCallboy" =
    "Electric Callboy")."""
    return artist_slug(name).replace("_", "")


HANDLE_SUFFIX = re.compile(r"(?<=\w)(?:official|officiel|music|vevo)$", re.IGNORECASE)


def tidy_name(name: str) -> str:
    """'@ElectricCallboy' -> 'ElectricCallboy'; a one-word handle loses 'Official':
    'FiNCHOFFiCiAL' -> 'FiNCH', 'RidsaOfficiel' -> 'Ridsa'."""
    name = clean_spaces(re.sub(r"(?<!\w)@(?=\w)", "", name)).strip(" -–—")
    if " " not in name and len(stripped := HANDLE_SUFFIX.sub("", name)) >= 2:
        name = stripped
    return name


def _names(text: str) -> list[str]:
    text = re.split(r"\s*[\(\[]|\s+[-–—|]\s+", text)[0]     # "J.I.D (from the series ...)" -> "J.I.D"
    return [n for n in (tidy_name(x) for x in NAME_SPLIT.split(text)) if n]


def featured_in(text: str) -> list[str]:
    """Artists named after feat./ft./featuring/(with ...) in a title or artist name."""
    out: list[str] = []
    for m in FEAT_IN_BRACKETS.finditer(text or ""):
        out += _names(m.group(1))
    rest = FEAT_IN_BRACKETS.sub("", text or "")
    if m := FEAT_TRAILING.search(rest):
        out += _names(m.group(1))
    return out


def add_featured(conn: sqlite3.Connection, track_id: str, names: list[str], main: str | None = None) -> int:
    main_key = compact(main) if main else None
    n = 0
    for name in names:
        key = compact(name)
        if not key or key == main_key:
            continue
        n += conn.execute("INSERT OR IGNORE INTO track_artists(track_id, artist, artist_compact) VALUES (?, ?, ?)",
                          (track_id, name, key)).rowcount
    return n


def record(conn: sqlite3.Connection, track_id: str, artist: str, title: str, payload: dict | None = None) -> None:
    """Featured artists of one incoming play (called for every play imported)."""
    names = featured_in(title) + featured_in(artist)
    info = ((payload or {}).get("track_metadata") or {}).get("additional_info") or {}
    names += [tidy_name(a) for a in (info.get("artist_names") or [])[1:]]
    if names:
        main = conn.execute("SELECT artist FROM tracks WHERE track_id = ?", (track_id,)).fetchone()
        add_featured(conn, track_id, names, main[0] if main else None)


class _Catalog:
    """Which names are artists in the vault, and which whole names are bands."""

    def __init__(self, conn: sqlite3.Connection):
        self.tracks: Counter = Counter()
        self.display: dict[str, Counter] = defaultdict(Counter)
        for artist, n in conn.execute("SELECT artist, COUNT(*) FROM tracks GROUP BY artist"):
            self.tracks[compact(artist)] += n
            self.display[compact(artist)][artist] += n
        self.mb_bands = {compact(name) for (name,) in conn.execute(
            "SELECT COALESCE(mb_name, name) FROM artist_info WHERE status = 'found'")}

    def known(self, name: str) -> bool:
        return self.tracks[compact(name)] > 0

    def name(self, name: str) -> str:
        """The spelling used most in the vault, e.g. 'ElectricCallboy' -> 'Electric Callboy'."""
        spellings = self.display.get(compact(name))
        return spellings.most_common(1)[0][0] if spellings else name

    def is_band(self, whole: str) -> bool:
        """A whole name that is one artist: MusicBrainz says so, or (for '&' and 'with') it's
        the artist of several tracks. A comma or an 'x' is a band name only for MusicBrainz."""
        key = compact(whole)
        if key in self.mb_bands:
            return True
        if STRONG.search(whole) or "," in whole:
            return False
        return self.tracks[key] >= BAND_MIN_TRACKS


def split_collaboration(artist: str, catalog: _Catalog) -> tuple[str, list[str]] | None:
    """('BABYMETAL', ['Electric Callboy']) for 'BABYMETAL x @ElectricCallboy', or None."""
    if m := GROUP_WITH_MEMBERS.match(artist):   # a group and its members: the group is the artist
        return catalog.name(tidy_name(m.group(1))), []
    parts = _parts(artist, catalog)
    if len(parts) < 2 or catalog.is_band(artist):
        return None
    if any(compact(p) in NOT_A_NAME or len(compact(p)) < 2 for p in parts):   # "Leslie Odom, Jr."
        return None
    if not STRONG.search(artist) and not any(catalog.known(p) for p in parts):
        return None   # "A & B" with neither known: maybe a duo, leave it
    return catalog.name(parts[0]), [catalog.name(p) for p in parts[1:]]


def _parts(artist: str, catalog: _Catalog) -> list[str]:
    """Split on separators, but keep names that contain one: 'Lil Nas X X Michael Jackson'
    gives ['Lil Nas X', 'Michael Jackson'] when 'Lil Nas X' is in the vault."""
    seps = [(m.start(), m.start() + len(m.group(1)))
            for m in re.finditer(f"(?=({SPLIT.pattern}))", artist, flags=re.IGNORECASE)]
    out: list[str] = []
    pos = 0
    while True:
        cuts = [(a, b) for a, b in seps if a > pos]
        if not cuts:
            out.append(artist[pos:])
            break
        known = [(a, b) for a, b in cuts if catalog.known(tidy_name(artist[pos:a]))]
        a, b = known[-1] if known else cuts[0]     # the longest known name, else the first cut
        out.append(artist[pos:a])
        pos = b
    return [n for n in (tidy_name(x) for x in out) if n]


def fix_collaborations(conn: sqlite3.Connection) -> dict:
    """Give collaboration tracks their main artist: rename them, or merge them into the same
    song already in the vault (e.g. 'BABYMETAL x @ElectricCallboy – RATATATA' into
    'BABYMETAL – RATATATA'). The old name stays as an alias, so future imports match."""
    catalog = _Catalog(conn)
    out = {"renamed": 0, "merged": 0}
    rows = conn.execute("SELECT track_id, artist, title, canonical_key FROM tracks").fetchall()
    for row in rows:
        if not SPLIT.search(row["artist"]) and "@" not in row["artist"] and not GROUP_WITH_MEMBERS.match(row["artist"]):
            continue
        split = split_collaboration(row["artist"], catalog)
        if split is None:
            if "@" in row["artist"] and (name := tidy_name(row["artist"])) != row["artist"]:
                split = (catalog.name(name), [])
            else:
                continue
        main, featured = split
        _, base, variant = clean_title(row["title"])
        key = canonical_key(main, base, variant)
        other = conn.execute("SELECT track_id FROM tracks WHERE canonical_key = ? AND track_id != ?",
                             (key, row["track_id"])).fetchone()
        if other:
            merge_tracks(conn, other[0], row["track_id"])
            target = other[0]
            out["merged"] += 1
        else:
            conn.execute("INSERT OR IGNORE INTO track_aliases(alias_key, track_id, match_method, confidence) "
                         "VALUES (?, ?, 'manual', 1.0)", (row["canonical_key"], row["track_id"]))
            conn.execute("UPDATE tracks SET artist = ?, canonical_key = ? WHERE track_id = ?",
                         (main, key, row["track_id"]))
            target = row["track_id"]
            out["renamed"] += 1
        add_featured(conn, target, featured, main)
        styles.apply(conn, track_id=target)
    conn.commit()
    return out


def backfill(conn: sqlite3.Connection, reparse) -> int:
    """Featured artists of the plays already imported (from their raw rows)."""
    import json
    n = 0
    for row in conn.execute(
            """SELECT s.source_type, s.payload_json, p.track_id FROM staging_raw s JOIN plays p ON p.play_id = s.play_id
               WHERE s.payload_json LIKE '%feat%' OR s.payload_json LIKE '%ft.%' OR s.payload_json LIKE '%(with %'
                  OR s.payload_json LIKE '%artist_names%'""").fetchall():
        payload = json.loads(row["payload_json"])
        rec = reparse(row["source_type"], payload)
        if rec:
            before = conn.total_changes
            record(conn, row["track_id"], rec.artist, rec.title, payload)
            n += conn.total_changes - before
    conn.commit()
    return n


# ------------------------------------------------------------------ stats
class Credits:
    """Every artist of every track, grouped by compact key, for stats."""

    def __init__(self, conn: sqlite3.Connection):
        self.featured: dict[str, list[str]] = defaultdict(list)
        self.spellings: dict[str, Counter] = defaultdict(Counter)
        for track_id, artist, key in conn.execute("SELECT track_id, artist, artist_compact FROM track_artists"):
            self.featured[track_id].append(key)
            self.spellings[key][artist] += 0
        for artist, n in conn.execute("SELECT artist, COUNT(*) FROM tracks GROUP BY artist"):
            self.spellings[compact(artist)][artist] += n + 1

    def keys(self, track_id: str, main_artist: str) -> list[str]:
        main = compact(main_artist)
        return [main] + [k for k in self.featured.get(track_id, ()) if k != main]

    def name(self, key: str) -> str:
        spellings = self.spellings.get(key)
        return spellings.most_common(1)[0][0] if spellings else key
