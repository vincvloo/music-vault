"""Google Takeout / Data Portability YouTube watch history (JSON)."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import db
from ..normalize import channel_artist, is_music_channel, split_artist_title
from .base import PlayRecord, event_key

SOURCE = "youtube_takeout"

# "Watched <title>" in the account languages we expect; extend as needed.
_PREFIXES = [
    r"^Watched\s+", r"^A regardé\s+", r"^Vous avez regardé\s+", r"^Has visto\s+",
]
_SUFFIXES = [r"\s+bekeken$", r"\s+gekeken$"]
_PREFIX_RE = re.compile("|".join(_PREFIXES))
_SUFFIX_RE = re.compile("|".join(_SUFFIXES))


def video_id(url: str | None) -> str | None:
    if not url:
        return None
    u = urlparse(url)
    if u.hostname and u.hostname.endswith("youtu.be"):
        return u.path.lstrip("/") or None
    return (parse_qs(u.query).get("v") or [None])[0]


def strip_watched(title: str) -> str:
    return _SUFFIX_RE.sub("", _PREFIX_RE.sub("", title)).strip()


def parse_entries(entries: list[dict], source_type: str = SOURCE) -> Iterator[PlayRecord]:
    for e in entries:
        vid = video_id(e.get("titleUrl"))
        if not vid or not e.get("time"):
            continue  # removed videos, "Visited ..." entries
        if any("Google Ads" in (d.get("name") or "") for d in e.get("details", [])):
            continue  # ads
        header = e.get("header", "")
        subtitles = e.get("subtitles") or []
        channel = subtitles[0].get("name", "") if subtitles else ""
        video_title = strip_watched(e.get("title", ""))
        if not video_title or video_title == e.get("titleUrl"):
            continue

        is_ytm = header == "YouTube Music"
        music = "music" if is_ytm or is_music_channel(channel) else "candidate"

        if channel.endswith(" - Topic") or (is_ytm and channel and not split_artist_title(video_title)):
            artist, title = channel_artist(channel), video_title
        else:
            split = split_artist_title(video_title)
            if split:
                artist, title = split
            else:
                artist, title = channel_artist(channel) or "Unknown", video_title

        played = db.to_iso(db.from_iso(e["time"]))
        yield PlayRecord(
            source_type=source_type,
            source_event_key=event_key(SOURCE, e["time"], vid),  # same key for Takeout & API
            payload=e,
            artist=artist,
            title=title,
            played_at_utc=played,
            platform="youtube_music" if is_ytm else "youtube",
            youtube_video_id=vid,
            music=music,
            channel=channel or None,
        )


def parse_file(path: Path, source_type: str = SOURCE) -> Iterator[PlayRecord]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    yield from parse_entries(data, source_type)


def looks_like(sample: object) -> bool:
    return isinstance(sample, list) and any(
        isinstance(s, dict) and "time" in s and "YouTube" in str(s.get("header", ""))
        for s in sample[:50]
    )
