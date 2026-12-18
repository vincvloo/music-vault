"""Common records produced by every parser."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


def event_key(*parts: object) -> str:
    raw = "|".join("" if p is None else str(p) for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


@dataclass
class PlayRecord:
    source_type: str
    source_event_key: str
    payload: dict
    artist: str
    title: str
    played_at_utc: str               # start of playback, ISO UTC
    platform: str                    # spotify | youtube | youtube_music
    precision: str = "second"        # second | minute
    album: str | None = None
    spotify_uri: str | None = None
    youtube_video_id: str | None = None
    ms_played: int | None = None
    duration_ms: int | None = None
    device_type: str | None = None
    skipped: int | None = None
    conn_country: str | None = None
    music: str = "music"             # music | candidate (YouTube, needs a catalog/whitelist check)
    channel: str | None = None

    def payload_json(self) -> str:
        return json.dumps(self.payload, ensure_ascii=False)


@dataclass
class LoveRecord:
    """A row from the legacy Excel sheet."""
    source_event_key: str
    payload: dict
    artist: str | None               # None when the row couldn't be split
    title: str | None
    appearance_count: int | None = None
    diff_years: int | None = None
    raw_text: str = ""
    extra: dict = field(default_factory=dict)
