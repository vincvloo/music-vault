"""ListenBrainz listens (api.listenbrainz.org/1/user/<name>/listens).

ListenBrainz records Spotify plays through its own Spotify app, which works for Free accounts.
Only Spotify listens are kept: YouTube already comes from Google, so other services would
be counted twice.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime

from .. import db
from .base import PlayRecord, event_key

SOURCE = "listenbrainz"
SPOTIFY_TRACK = re.compile(r"open\.spotify\.com/track/([A-Za-z0-9]{22})|spotify:track:([A-Za-z0-9]{22})")


def spotify_uri(info: dict) -> str | None:
    for value in (info.get("spotify_id"), info.get("origin_url")):
        if m := SPOTIFY_TRACK.search(value or ""):
            return f"spotify:track:{m.group(1) or m.group(2)}"
    return None


def is_spotify(info: dict) -> bool:
    service = " ".join(str(info.get(k) or "") for k in ("music_service", "music_service_name", "media_player")).lower()
    return "spotify" in service or spotify_uri(info) is not None


def parse_listens(listens: Iterable[dict]) -> Iterator[PlayRecord]:
    for listen in listens:
        meta = listen.get("track_metadata") or {}
        info = meta.get("additional_info") or {}
        title = meta.get("track_name")
        names = info.get("artist_names") or []
        artist = names[0] if names else meta.get("artist_name")   # main artist, as in Spotify's exports
        if not title or not artist or not listen.get("listened_at") or not is_spotify(info):
            continue
        ts = int(listen["listened_at"])
        duration = info.get("duration_ms") or (info.get("duration") and int(info["duration"]) * 1000)
        yield PlayRecord(
            source_type=SOURCE,
            source_event_key=event_key(SOURCE, ts, listen.get("recording_msid") or f"{artist}|{title}"),
            payload=listen,
            artist=artist,
            title=title,
            album=meta.get("release_name"),
            played_at_utc=db.to_iso(datetime.fromtimestamp(ts, UTC)),
            platform="spotify",
            spotify_uri=spotify_uri(info),
            duration_ms=int(duration) if duration else None,
        )
