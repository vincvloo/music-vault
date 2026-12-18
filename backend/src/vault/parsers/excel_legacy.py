"""Legacy Excel sheet: every row is a loved track (decision D6)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from openpyxl import load_workbook

from ..normalize import clean_spaces, split_artist_title
from .base import LoveRecord, event_key

# Header keywords -> field. Matched case-insensitively against header cells.
SONG_KEYS = ("song", "artist", "titre", "chanson", "track")
COUNT_KEYS = ("number", "appear", "nombre", "count", "nb")
DIFF_KEYS = ("diff",)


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


def find_columns(rows: list[tuple]) -> tuple[int, dict[str, int]]:
    """Return (header_row_index, {field: column_index}). Prefers a row with the song column plus
    a count/diff column, so a title row like "My loved songs" isn't taken as the header."""
    fallback: tuple[int, dict[str, int]] | None = None
    for i, row in enumerate(rows[:20]):
        headers = [str(c).strip() if c is not None else "" for c in row]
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
            return i, cols
        if "song" in cols and fallback is None:
            fallback = (i, cols)
    if fallback:
        return fallback
    raise ValueError("Could not find a Song/artist header in the first 20 rows")


def parse_rows(rows: list[tuple], sheet: str = "") -> Iterator[LoveRecord]:
    header_i, cols = find_columns(rows)
    headers = [str(c) if c is not None else "" for c in rows[header_i]]
    for row in rows[header_i + 1:]:
        raw = row[cols["song"]] if cols["song"] < len(row) else None
        if raw is None or not str(raw).strip():
            continue
        text = clean_spaces(str(raw))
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


def parse_file(path: Path) -> Iterator[LoveRecord]:
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    yield from parse_rows(rows, ws.title)
