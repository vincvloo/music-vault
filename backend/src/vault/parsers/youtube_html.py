"""Google Takeout YouTube history in HTML format (the Takeout default when JSON isn't chosen).

Each entry is turned into the same dict shape as the JSON export (header, title, titleUrl,
subtitles, time), then handed to the JSON parser. Because the event key only depends on the
timestamp and video id, a later JSON or Data Portability import recognises the same plays.

Supported date formats (the account language decides which one Takeout writes):
  FR: "18 déc. 2026, 12:56:39 CET"
  EN: "Dec 18, 2026, 12:56:39 PM CET"
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone

from .base import PlayRecord
from .youtube_takeout import parse_entries

_ENTRY_SPLIT = '<div class="outer-cell'
_HEADER = re.compile(r'mdl-typography--title">(.*?)<br', re.DOTALL)
_BODY = re.compile(r'mdl-typography--body-1">(.*?)</div>', re.DOTALL)
_LINK = re.compile(r'<a href="([^"]+)">(.*?)</a>', re.DOTALL)
_TAGS = re.compile(r"<[^>]+>")

MONTHS = {
    # French abbreviations as written by Takeout
    "janv": 1, "févr": 2, "fevr": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6,
    "juil": 7, "août": 8, "aout": 8, "sept": 9, "oct": 10, "nov": 11, "déc": 12, "dec": 12,
    # English
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9,
}
TZ_OFFSETS = {
    "UTC": 0, "GMT": 0, "WET": 0, "WEST": 1, "BST": 1, "IST": 1, "CET": 1, "CEST": 2,
    "EET": 2, "EEST": 3, "MSK": 3, "EST": -5, "EDT": -4, "CST": -6, "CDT": -5,
    "MST": -7, "MDT": -6, "PST": -8, "PDT": -7,
}
_FR_DATE = re.compile(r"(\d{1,2}) ([^\W\d]+)\.? (\d{4}),? (\d{1,2}):(\d{2}):(\d{2}) ([A-Z]{2,5})")
_EN_DATE = re.compile(
    r"([A-Za-z]{3,4})\.? (\d{1,2}), (\d{4}),? (\d{1,2}):(\d{2}):(\d{2})\s*([AP]M)? ([A-Z]{2,5})")


def _text(fragment: str) -> str:
    text = html.unescape(_TAGS.sub("", fragment))
    return unicodedata.normalize("NFKC", text).strip()


def parse_date(text: str) -> str | None:
    """Localized Takeout date -> ISO UTC ('...Z'), or None if the format is unknown."""
    text = unicodedata.normalize("NFKC", text).strip()
    m = _FR_DATE.search(text)
    if m:
        day, mon, year, hh, mm, ss, tz = m.groups()
        am_pm = None
    else:
        m = _EN_DATE.search(text)
        if not m:
            return None
        mon, day, year, hh, mm, ss, am_pm, tz = m.groups()
    month = MONTHS.get(mon.lower().rstrip("."))
    if month is None or tz not in TZ_OFFSETS:
        return None
    hour = int(hh)
    if am_pm:
        hour = hour % 12 + (12 if am_pm == "PM" else 0)
    local = datetime(int(year), month, int(day), hour, int(mm), int(ss),
                     tzinfo=timezone(timedelta(hours=TZ_OFFSETS[tz])))
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def html_to_entries(doc: str) -> Iterator[dict]:
    """Yield JSON-shaped entries. Entries whose date can't be read are yielded with
    time=None so the caller can count them."""
    for chunk in doc.split(_ENTRY_SPLIT)[1:]:
        header_m = _HEADER.search(chunk)
        body_m = _BODY.search(chunk)
        if not header_m or not body_m:
            continue
        header = _text(header_m.group(1))          # "YouTube" or "YouTube Music" (nbsp normalised)
        body = body_m.group(1)
        links = _LINK.findall(body)
        watch = next(((u, t) for u, t in links if "watch?v=" in u), None)
        if watch is None:
            continue                                 # removed videos, searches, visits
        channel = next(((u, t) for u, t in links if "/channel/" in u or "/@" in u), None)
        parts = [p for p in (_text(x) for x in body.split("<br>")) if p]
        entry = {
            "header": header,
            "title": "Watched " + _text(watch[1]),
            "titleUrl": html.unescape(watch[0]),
            "time": parse_date(parts[-1]) if parts else None,
        }
        if channel:
            entry["subtitles"] = [{"name": _text(channel[1]), "url": html.unescape(channel[0])}]
        if "Google Ads" in chunk:
            entry["details"] = [{"name": "From Google Ads"}]
        yield entry


def looks_like(name: str, raw: bytes) -> bool:
    return name.lower().endswith("watch-history.html") and b"outer-cell" in raw[:200_000]


def parse_html(raw: bytes) -> tuple[Iterator[PlayRecord], dict]:
    """Returns (records, stats). stats['unreadable_dates'] is filled as records are consumed."""
    stats = {"unreadable_dates": 0}
    entries = html_to_entries(raw.decode("utf-8", errors="replace"))

    def good() -> Iterator[dict]:
        for e in entries:
            if e["time"] is None:
                stats["unreadable_dates"] += 1
                continue
            yield e

    return parse_entries(good()), stats
