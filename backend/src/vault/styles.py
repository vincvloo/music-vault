"""Styles and genres.

- A **style** is a precise label: "Hard rock", "Post-grunge", "Rap français". An artist has one or
  more styles; a song has its artist's styles, unless you give the song its own.
- A **genre** groups styles: "Hard rock" and "Post-grunge" are Rock. Each style gets a genre
  automatically (rules below); you can move a style to another genre (table style_genres).
  A short list of genres keeps the "over time" chart readable.

Where an artist's styles come from, first one available wins (decision D7):

    set by you (artist_tags source 'manual')  >  your Excel sheet  >  MusicBrainz  >  AI

Denormalized on tracks (recomputed by apply()):
    secondary_styles_json  the song's styles, in order
    genres_json            their genres, main first
    primary_style          the main genre (used by charts)
    style_source           manual (song) | artist (you edited the artist) | excel | musicbrainz | ai | unclassified
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict

from .normalize import artist_slug, strip_accents

# Checked in this order: the first rule with a keyword in the style wins, so specific genres come
# before broad ones ("pop punk" -> Punk, "pop rock" -> Rock, "art pop" -> Pop).
# Keywords match whole words; a trailing * also matches longer words ("metal*" -> "metalcore").
RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Metal", ("metal*", "deathcore", "djent", "grindcore")),
    ("Punk", ("punk", "hardcore", "screamo")),
    ("Hip-hop", ("hip hop", "hip-hop", "hiphop", "rap", "trap", "drill", "grime", "boom bap", "horrorcore")),
    ("Soundtrack", ("soundtrack", "score", "video game music", "anime", "musical", "film music", "ost")),
    ("Chanson", ("chanson", "variete", "varietes")),
    ("Classical", ("classical", "orchestral", "baroque", "opera", "symphon*")),
    ("Jazz", ("jazz*", "swing", "bebop", "big band")),
    ("R&B / Soul", ("r&b", "rnb", "rhythm and blues", "soul", "funk", "motown", "disco", "gospel", "doo-wop", "doo wop")),
    ("Reggae", ("reggae", "dancehall", "ska", "dub", "roots reggae")),
    ("Latin", ("latin", "reggaeton", "salsa", "bachata", "flamenco", "cumbia", "bossa nova", "tango")),
    ("Country", ("country",)),
    ("Blues", ("blues",)),
    ("Folk", ("folk", "acoustic", "singer-songwriter", "singer/songwriter", "americana", "bluegrass")),
    ("Electronic", ("electro*", "house", "techno", "trance", "dubstep", "edm", "drum and bass", "drum & bass",
                    "dnb", "synth*", "ambient", "idm", "downtempo", "chillwave", "lo-fi", "lofi",
                    "future bass", "eurodance", "breakbeat", "hardstyle", "trip hop", "trip-hop", "folktronica")),
    ("Rock", ("rock", "rockabilly", "grunge", "britpop", "shoegaze", "emo", "alternative", "post-punk", "new wave")),
    ("Pop", ("pop", "idol", "boy band", "girl group")),
    ("World", ("world", "traditional", "joik", "celtic", "afrobeat")),
]
_RULE_RES = [(name, re.compile("|".join(
    r"\b" + re.escape(k[:-1]) if k.endswith("*") else r"\b" + re.escape(k) + r"(?![\w&])" for k in keys)))
    for name, keys in RULES]
# Whole styles whose genre the word rules get wrong.
EXACT = {
    "punk rock": "Punk", "punk": "Punk", "rap hardcore": "Hip-hop", "hardcore hip hop": "Hip-hop",
    "trancecore": "Metal", "electronicore": "Metal", "nintendocore": "Metal",
    "kpop": "Pop", "k pop": "Pop", "j pop": "Pop", "boy group": "Pop", "dance": "Electronic",
    "indie": "Rock", "alternatve roc": "Rock", "cloud rap": "Hip-hop", "cloud rape": "Hip-hop",
}
OTHER = "Other"
GENRES = [name for name, _ in RULES] + [OTHER]

# MusicBrainz tags that describe something other than the music.
NOT_A_STYLE = re.compile(
    r"^(seen live|male vocalists?|female vocalists?|\d{2,4}s?|favorites?|favourites?|awesome|beautiful|love|"
    r"cover|covers|live|remix|composer|producer|singer|rapper|band|female vocals?|female fronted|male fronted|"
    r"politically charged|gen z|queer|lgbtq?\+?|christian|instrumental|vocal|lyrical|catchy|energetic|"
    r"british|english|scottish|welsh|irish|american|canadian|australian|french|belgian|swiss|german|austrian|"
    r"dutch|swedish|norwegian|danish|finnish|icelandic|spanish|italian|portuguese|brazilian|japanese|korean|"
    r"uk|usa|us|england|scotland|ireland|america|canada|australia|france|belgique|belgium|germany|sweden|"
    r"norway|denmark|finland|iceland|spain|italy|japan|korea|quebec|europe|european)$")
MAX_STYLES = 5
MIN_SHARE = 0.25      # a MusicBrainz tag needs ≥ 25 % of the top tag's votes to count as a style
SOURCE_ORDER = ("manual", "excel", "musicbrainz", "ai")


def _fold(text: str) -> str:
    return " ".join(strip_accents(text).lower().replace("’", "'").split())


def style_key(style: str) -> str:
    """"Hip-Hop", "hip hop" and "Hip hop " are the same style."""
    return " ".join(_fold(style).replace("-", " ").split())


def tidy(style: str) -> str:
    s = " ".join(style.split()).strip(" ,;/")
    return s[:1].upper() + s[1:] if s else s


def style_of(tag: str) -> str | None:
    """Automatic genre of a style, or None if no rule knows it."""
    t = _fold(tag)
    if style_key(t) in EXACT:
        return EXACT[style_key(t)]
    # The last word usually names the genre ("symphonic rock", "alternative pop", "rap metal"),
    # so try it first, then the whole style ("hip-hop francais", "drum and bass").
    last = re.split(r"[\s/:;,]+", t)[-1]
    for text in (last, t):
        for name, rx in _RULE_RES:
            if rx.search(text):
                return name
    return None


def pick_styles(tags: list[tuple[str, float]], source: str) -> list[str]:
    """An artist's styles from one source's tags [(tag, weight)], best first, no duplicates."""
    ranked = sorted(tags, key=lambda tw: -tw[1])
    if source in ("musicbrainz", "ai"):
        ranked = [(t, w) for t, w in ranked if not NOT_A_STYLE.match(_fold(t))]
        if ranked:
            top = ranked[0][1]
            ranked = [(t, w) for t, w in ranked if w >= top * MIN_SHARE][:MAX_STYLES]
    return _unique([t for t, _ in ranked])


def _unique(styles: list[str]) -> list[str]:
    out, seen = [], set()
    for s in styles:
        s = tidy(s)[:60]
        k = style_key(s)
        if k and k not in seen and re.search(r"\w", k):
            seen.add(k)
            out.append(s)
    return out[:20]


def _rank(scored: dict[str, float]) -> list[str]:
    """Genres by weight; "Other" goes last when a real genre exists."""
    return sorted(scored, key=lambda g: (g == OTHER, -scored[g]))


class Genres:
    """Style -> genre, with your own regrouping first."""

    def __init__(self, conn: sqlite3.Connection | None = None):
        self.manual = dict(conn.execute("SELECT style_key, genre FROM style_genres").fetchall()) if conn else {}

    def of(self, style: str) -> str:
        return self.manual.get(style_key(style)) or style_of(style) or OTHER

    def summarize(self, styles: list[str]) -> list[str]:
        """Genres of these styles, the main one first (earlier styles weigh more)."""
        score: dict[str, float] = defaultdict(float)
        for i, s in enumerate(styles):
            score[self.of(s)] += 1 / (i + 1)
        return _rank(score)


def summarize(tags: list[tuple[str, float]]) -> tuple[str | None, list[str]]:
    """MusicBrainz tags [(tag, votes)] -> (main genre, styles), automatic genres only."""
    styles = pick_styles(tags, "musicbrainz")
    genres = Genres().summarize(styles)
    return (genres[0] if genres else None), styles


def _by_source(conn: sqlite3.Connection, key: str) -> dict[str, list[tuple[str, float]]]:
    out: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for source, tag, weight in conn.execute("SELECT source, tag, weight FROM artist_tags WHERE artist_key = ?", (key,)):
        out[source].append((tag, weight))
    return out


def artist_styles(conn: sqlite3.Connection, key: str, automatic: bool = False) -> tuple[list[str], str]:
    """(styles, source) of one artist: the first source that has any.
    automatic=True ignores your own edits (to show what the sheet / MusicBrainz say)."""
    tags = _by_source(conn, key)
    for src in SOURCE_ORDER[1:] if automatic else SOURCE_ORDER:
        styles = pick_styles(tags.get(src, []), src)
        if styles:
            return styles, src
    return [], "unclassified"


def set_artist_styles(conn: sqlite3.Connection, artist: str, styles: list[str]) -> None:
    """Your own styles for an artist (empty: back to automatic)."""
    key = artist_slug(artist)
    conn.execute("DELETE FROM artist_tags WHERE artist_key = ? AND source = 'manual'", (key,))
    conn.executemany("INSERT INTO artist_tags(artist_key, source, tag, weight) VALUES (?, 'manual', ?, ?)",
                     [(key, s, 1.0 / (i + 1)) for i, s in enumerate(_unique(styles))])


def set_track_styles(conn: sqlite3.Connection, track_id: str, styles: list[str]) -> None:
    """Styles for one song only (empty: the song uses its artist's styles again)."""
    conn.execute("DELETE FROM track_styles WHERE track_id = ?", (track_id,))
    conn.executemany("INSERT INTO track_styles(track_id, style, position) VALUES (?, ?, ?)",
                     [(track_id, s, i) for i, s in enumerate(_unique(styles))])


def set_genre(conn: sqlite3.Connection, style: str, genre: str | None) -> None:
    """Move a style to another genre (None: back to the automatic genre)."""
    conn.execute("DELETE FROM style_genres WHERE style_key = ?", (style_key(style),))
    if genre and genre.strip():
        conn.execute("INSERT INTO style_genres(style_key, style, genre) VALUES (?, ?, ?)",
                     (style_key(style), tidy(style), tidy(genre)[:40]))


def apply(conn: sqlite3.Connection, artist_key: str | None = None, track_id: str | None = None) -> int:
    """Recompute styles, genres and country of every track (or one artist's, or one song).
    Returns how many of those tracks have a style."""
    genres = Genres(conn)
    own: dict[str, list[str]] = defaultdict(list)
    for tid, style in conn.execute("SELECT track_id, style FROM track_styles ORDER BY track_id, position"):
        own[tid].append(style)
    country = dict(conn.execute(
        "SELECT artist_key, country FROM artist_info WHERE status = 'found' AND country IS NOT NULL").fetchall())

    cache: dict[str, tuple[list[str], str]] = {}
    styled = 0
    updates = []
    rows = conn.execute("SELECT track_id, artist FROM tracks" + (" WHERE track_id = ?" if track_id else ""),
                        (track_id,) if track_id else ()).fetchall()
    for tid, artist in rows:
        key = artist_slug(artist)
        if artist_key and key != artist_key:
            continue
        if tid in own:
            styles, src = own[tid], "manual"
        else:
            if key not in cache:
                cache[key] = artist_styles(conn, key)
            styles, src = cache[key]
            src = "artist" if src == "manual" else src
        g = genres.summarize(styles)
        styled += bool(styles)
        updates.append((g[0] if g else None, json.dumps(styles, ensure_ascii=False),
                        json.dumps(g, ensure_ascii=False), src, country.get(key), tid))
    conn.executemany("UPDATE tracks SET primary_style = ?, secondary_styles_json = ?, genres_json = ?, "
                     "style_source = ?, country = ? WHERE track_id = ?", updates)
    conn.commit()
    return styled


def catalog(conn: sqlite3.Connection) -> list[dict]:
    """Every style in use: its genre (and whether you moved it) and how many songs have it."""
    genres = Genres(conn)
    count: dict[str, int] = defaultdict(int)
    name: dict[str, str] = {}
    for (styles_json,) in conn.execute("SELECT secondary_styles_json FROM tracks"):
        for s in json.loads(styles_json or "[]"):
            k = style_key(s)
            count[k] += 1
            name.setdefault(k, s)
    for k, s in conn.execute("SELECT style_key, style FROM style_genres"):
        name.setdefault(k, s)
    return sorted(({"style": name[k], "genre": genres.of(name[k]), "auto_genre": style_of(name[k]) or OTHER,
                    "moved": k in genres.manual, "tracks": count.get(k, 0)} for k in name),
                  key=lambda r: (-r["tracks"], r["style"]))
