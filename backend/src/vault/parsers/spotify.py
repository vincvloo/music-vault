"""Spotify exports: Extended Streaming History and Account data."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .. import db
from .base import PlayRecord, event_key

COMPLETE_MS = 30_000


def device_type(platform: str | None) -> str | None:
    if not platform:
        return None
    p = platform.lower()
    if "android" in p or "ios" in p or "iphone" in p:
        return "mobile"
    if "windows" in p or "osx" in p or "os x" in p or "macos" in p or "linux" in p or "desktop" in p:
        return "desktop"
    if "web_player" in p or "web player" in p:
        return "web"
    if any(k in p for k in ("cast", "speaker", "sonos", "echo", "alexa", "partner", "tv")):
        return "smart_speaker"
    return "other"


def parse_extended(entries: list[dict]) -> Iterator[PlayRecord]:
    for e in entries:
        title = e.get("master_metadata_track_name")
        artist = e.get("master_metadata_album_artist_name")
        if not title or not artist:
            continue  # podcasts, audiobooks, unknown
        ms = int(e.get("ms_played") or 0)
        end = db.from_iso(e["ts"])
        start = db.to_iso(end - timedelta(milliseconds=ms))
        yield PlayRecord(
            source_type="spotify_extended",
            source_event_key=event_key("spotify_extended", e["ts"], e.get("spotify_track_uri"), ms),
            payload=e,
            artist=artist,
            title=title,
            album=e.get("master_metadata_album_album_name"),
            played_at_utc=start,
            platform="spotify",
            spotify_uri=e.get("spotify_track_uri"),
            ms_played=ms,
            device_type=device_type(e.get("platform")),
            skipped=None if e.get("skipped") is None else int(bool(e.get("skipped"))),
            conn_country=e.get("conn_country"),
        )


def parse_account_data(entries: list[dict]) -> Iterator[PlayRecord]:
    for e in entries:
        title, artist = e.get("trackName"), e.get("artistName")
        if not title or not artist or title == "Unknown Track":
            continue
        ms = int(e.get("msPlayed") or 0)
        end = datetime.strptime(e["endTime"], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
        start = db.to_iso(end - timedelta(milliseconds=ms))
        yield PlayRecord(
            source_type="spotify_account_data",
            source_event_key=event_key("spotify_account_data", e["endTime"], artist, title, ms),
            payload=e,
            artist=artist,
            title=title,
            played_at_utc=start,
            precision="minute",
            platform="spotify",
            ms_played=ms,
        )


def is_extended(sample: object) -> bool:
    return isinstance(sample, list) and any(
        isinstance(s, dict) and "ts" in s and "ms_played" in s for s in sample[:20]
    )


def is_account_data(sample: object) -> bool:
    return isinstance(sample, list) and any(
        isinstance(s, dict) and "endTime" in s and "msPlayed" in s for s in sample[:20]
    )


def parse_file(path: Path) -> Iterator[PlayRecord]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if is_extended(data):
        yield from parse_extended(data)
    elif is_account_data(data):
        yield from parse_account_data(data)
    else:
        raise ValueError(f"{path.name}: not a Spotify streaming history file")
