"""Legacy Excel sheet: every row is a loved track (decision D6).

Two layouts are read:
- table: separate Artist and Song columns, plus optional Album, Year, Style, YouTube link,
  Souvenir, Playlist, Language and Chords columns (headers in French or English);
- single column: one "Song / artist" cell per row, with optional count and "Diff years" columns.

Anything below the list (a stats block after a run of empty rows) is ignored.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from openpyxl import load_workbook

from ..normalize import clean_spaces, split_artist_title
from .base import LoveRecord, event_key

# ---------------------------------------------------------------- header detection
# Checked in this order: "Style artiste (wiki)" must be a style column, not the artist one.
TABLE_FIELDS: list[tuple[str, tuple[str, ...]]] = [
    ("style", ("style", "genre")),
    ("link", ("lien", "link", "youtube", "url")),
    ("souvenir", ("souvenir", "memor")),
    ("playlist", ("playlist",)),
    ("language", ("language", "langue")),
    ("chords", ("chord", "accord")),
    ("album", ("album",)),
    ("year", ("année", "annee", "year")),
    ("title", ("chanson", "song", "titre", "title", "track")),
    ("artist", ("artist",)),
]
SONG_KEYS = ("song", "artist", "titre", "chanson", "track")
COUNT_KEYS = ("number", "appear", "nombre", "count", "nb")
DIFF_KEYS = ("diff",)
EMPTY_ROWS_END = 5          # this many empty rows in a row = end of the list


def _match(header: str, keys: tuple[str, ...]) -> bool:
    h = header.lower()
    return any(k in h for k in keys)


def _to_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(round(float(str(value).replace(",", "."))))
    except ValueError:
        return None


def _cell_text(value: object) -> str:
    """Cell -> text. Song titles like "505" or "6:00" arrive as numbers or times."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, dt.time):
        return f"{value.hour}:{value.minute:02d}"
    return clean_spaces(str(value))


def _fold(text: str) -> str:
    """Case- and accent-insensitive key: "Norvège" and "norvege" fold the same."""
    text = unicodedata.normalize("NFKD", text.strip())
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def _table_columns(headers: list[str]) -> dict[str, int]:
    cols: dict[str, int] = {}
    for j, h in enumerate(headers):
        if not h:
            continue
        for name, keys in TABLE_FIELDS:
            if name not in cols and _match(h, keys):
                # A single "Song / artist" header is the other layout.
                if name == "title" and _match(h, ("artist",)):
                    break
                cols[name] = j
                break
    return cols


def find_columns(rows: list[tuple]) -> tuple[int, str, dict[str, int]]:
    """Return (header_row_index, layout, {field: column_index}), layout 'table' or 'single'."""
    fallback: tuple[int, str, dict[str, int]] | None = None
    for i, row in enumerate(rows[:20]):
        headers = [str(c).strip() if c is not None else "" for c in row]
        table = _table_columns(headers)
        if "artist" in table and "title" in table:
            return i, "table", table
        cols: dict[str, int] = {}
        for j, h in enumerate(headers):
            if not h:
                continue
            if "diff" not in cols and _match(h, DIFF_KEYS):
                cols["diff"] = j
            elif "song" not in cols and _match(h, SONG_KEYS):
                cols["song"] = j
            elif "count" not in cols and _match(h, COUNT_KEYS):
                cols["count"] = j
        if "song" in cols and len(cols) >= 2:
            return i, "single", cols
        if "song" in cols and fallback is None:
            fallback = (i, "single", cols)
    if fallback:
        return fallback
    raise ValueError("Could not find an Artist/Song header in the first 20 rows")


# ---------------------------------------------------------------- value clean-up
LANGUAGE_FIX = {
    "japonese": "Japanese", "portugese": "Portuguese", "finnois": "Finnish",
    "brusselaars": "Brussels dialect", "nc": None,
}
# Playlists that are really memories (shared moments) rather than moods.
PLAYLIST_TO_MEMORY = {
    "friend": "Friend", "matw": "MAtW", "metal around the world (matw)": "MAtW",
    "eurovision": "Eurovision", "league of legends": "LoL",
}
PLAYLIST_FIX = {"5am": "5AM", "morning motivation": "Motivation", "japonese": "Japanese"}
SOUVENIR_FIX = {
    "norvege": ["Norway"], "lol": ["LoL"], "arcane lol": ["Arcane", "LoL"],
    "17h of may": ["17th of May"], "japonese": ["Japanese"],
}
YOUTUBE_ID = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/)|youtu\.be/)([\w-]{11})")
SPOTIFY_ID = re.compile(r"open\.spotify\.com/(?:intl-\w+/)?track/(\w{22})")


def _split(value: object, seps: str = ",;") -> list[str]:
    text = _cell_text(value)
    return [p.strip() for p in re.split(f"[{seps}]", text) if p.strip()] if text else []


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


class _Display:
    """Picks one spelling per folded key: the most used one, capitalised ones winning ties."""

    def __init__(self) -> None:
        self.seen: dict[str, Counter] = {}

    def add(self, text: str) -> None:
        self.seen.setdefault(_fold(text), Counter())[text] += 1

    def get(self, text: str) -> str:
        forms = self.seen.get(_fold(text))
        if not forms:
            return _cap(text)
        best = max(forms.items(), key=lambda kv: (kv[1], sum(ch.isupper() for ch in kv[0]), kv[0]))[0]
        return _cap(best)


def _souvenir_parts(value: object) -> list[str]:
    out = []
    for part in _split(value):
        out.extend(SOUVENIR_FIX.get(_fold(part), [part]))
    return out


def _links(value: object) -> tuple[str | None, str | None]:
    text = _cell_text(value)
    yt = YOUTUBE_ID.search(text)
    sp = SPOTIFY_ID.search(text)
    return (yt.group(1) if yt else None, f"spotify:track:{sp.group(1)}" if sp else None)


def _styles(value: object) -> list[str]:
    seen, out = set(), []
    for s in _split(value):
        if _fold(s) not in seen:
            seen.add(_fold(s))
            out.append(_cap(s))
    return out


# ---------------------------------------------------------------- parsing
def _data_rows(rows: list[tuple], start: int, key_cols: list[int]) -> Iterator[tuple]:
    empty = 0
    for row in rows[start:]:
        if all(c >= len(row) or not _cell_text(row[c]) for c in key_cols):
            empty += 1
            if empty >= EMPTY_ROWS_END:
                return
            continue
        empty = 0
        yield row


def _parse_table(rows: list[tuple], header_i: int, cols: dict[str, int]) -> Iterator[LoveRecord]:
    headers = [str(c).strip() if c is not None else "" for c in rows[header_i]]

    def get(row: tuple, name: str) -> object:
        j = cols.get(name)
        return row[j] if j is not None and j < len(row) else None

    data = list(_data_rows(rows, header_i + 1, [cols["artist"], cols["title"]]))
    # First pass: collect spellings so "Norway"/"norway " or "Chill"/"chill" become one label.
    memories, playlists, chords = _Display(), _Display(), _Display()
    for row in data:
        for m in _souvenir_parts(get(row, "souvenir")):
            memories.add(m)
        for p in _split(get(row, "playlist")):
            (memories.add if _fold(p) in PLAYLIST_TO_MEMORY else playlists.add)(
                PLAYLIST_TO_MEMORY.get(_fold(p)) or PLAYLIST_FIX.get(_fold(p), p))
        for c in _split(get(row, "chords"), ";"):
            chords.add(c)

    for row in data:
        artist, title = _cell_text(get(row, "artist")), _cell_text(get(row, "title"))
        payload = {headers[j] or f"col{j}": _cell_text(v) or None for j, v in enumerate(row) if j < len(headers)}
        mems = [memories.get(m) for m in _souvenir_parts(get(row, "souvenir"))]
        lists = []
        for p in _split(get(row, "playlist")):
            if _fold(p) in PLAYLIST_TO_MEMORY:
                mems.append(memories.get(PLAYLIST_TO_MEMORY[_fold(p)]))
            else:
                lists.append(playlists.get(PLAYLIST_FIX.get(_fold(p), p)))
        langs = []
        for lang in _split(get(row, "language")):
            fixed = LANGUAGE_FIX.get(_fold(lang), _cap(lang))
            if fixed:
                langs.append(fixed)
        year = _to_int(get(row, "year"))
        yt_id, spotify_uri = _links(get(row, "link"))
        yield LoveRecord(
            source_event_key=event_key("excel_legacy", f"{_fold(artist)}::{_fold(title)}"),
            payload=payload,
            artist=artist or None,
            title=title or None,
            raw_text=f"{artist} - {title}",
            extra={
                "album": _cell_text(get(row, "album")) or None,
                "year": year if year and 1900 <= year <= dt.date.today().year + 1 else None,
                "styles": _styles(get(row, "style")),
                "youtube_video_id": yt_id,
                "spotify_uri": spotify_uri,
                "memories": list(dict.fromkeys(mems)),
                "tags": {"language": list(dict.fromkeys(langs)),
                         "playlist": list(dict.fromkeys(lists)),
                         "chords": list(dict.fromkeys(chords.get(c) for c in _split(get(row, "chords"), ";")))},
            },
        )


def _parse_single(rows: list[tuple], header_i: int, cols: dict[str, int]) -> Iterator[LoveRecord]:
    headers = [str(c) if c is not None else "" for c in rows[header_i]]
    for row in _data_rows(rows, header_i + 1, [cols["song"]]):
        text = _cell_text(row[cols["song"]] if cols["song"] < len(row) else None)
        if not text:
            continue
        payload = {headers[j] or f"col{j}": (str(v) if v is not None else None) for j, v in enumerate(row)}
        split = split_artist_title(text, allow_by=True)
        artist, title = split if split else (None, None)
        yield LoveRecord(
            source_event_key=event_key("excel_legacy", re.sub(r"\s+", " ", text.lower())),
            payload=payload,
            artist=artist,
            title=title,
            appearance_count=_to_int(row[cols["count"]]) if "count" in cols and cols["count"] < len(row) else None,
            diff_years=_to_int(row[cols["diff"]]) if "diff" in cols and cols["diff"] < len(row) else None,
            raw_text=text,
        )


def parse_rows(rows: list[tuple], sheet: str = "") -> Iterator[LoveRecord]:
    header_i, layout, cols = find_columns(rows)
    if layout == "table":
        yield from _parse_table(rows, header_i, cols)
    else:
        yield from _parse_single(rows, header_i, cols)


def parse_file(path: Path) -> Iterator[LoveRecord]:
    """Reads the music sheet: one named Music/Musique if present, else the first readable one."""
    wb = load_workbook(path, read_only=True, data_only=True)
    sheets = sorted(wb.worksheets, key=lambda ws: 0 if re.search(r"music|musique", ws.title, re.IGNORECASE) else 1)
    error: ValueError | None = None
    for ws in sheets:
        rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
        try:
            find_columns(rows)
        except ValueError as e:
            error = error or e
            continue
        wb.close()
        yield from parse_rows(rows, ws.title)
        return
    wb.close()
    raise error or ValueError("The workbook has no sheets")
