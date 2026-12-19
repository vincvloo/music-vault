"""Artist/title cleaning and canonical keys. See docs/ingestion-and-matching.md."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Words that make a bracketed or dash-suffixed segment pure noise (removed).
NOISE_WORDS = {
    "official", "video", "audio", "lyric", "lyrics", "visualizer", "visualiser", "hd", "hq",
    "4k", "1080p", "720p", "remaster", "remastered", "mv", "explicit", "clean", "color",
    "coded", "full", "album", "version", "stereo", "mono", "music", "song", "ultra", "uhd",
    "remastering", "digitally", "re", "mastered",
    # French (Takeout in French, French artists)
    "clip", "officiel", "officielle", "paroles", "visualiseur", "videoclip", "musique",
}
FILLER_WORDS = {"the", "with", "and", "in", "a", "of", "new", "s", "le", "la", "les", "en", "avec", "et", "l"}
# Words that make a segment a meaningful variant (kept, and part of the key).
VARIANT_WORDS = ["live", "acoustic", "remix", "instrumental", "demo", "unplugged", "edit", "cover"]

_BRACKETS = re.compile(r"\s*[\(\[\{]([^\)\]\}]*)[\)\]\}]")
_DASH_SUFFIX = re.compile(r"\s+[-–—]\s+(.+)$")
_FEAT = re.compile(r"\s*[\(\[]?\s*\b(?:feat|ft|featuring)\b\.?\s+[^\)\]]*[\)\]]?", re.IGNORECASE)
_SEPARATORS = [" - ", " – ", " — ", " | ", " / "]
_WS = re.compile(r"\s+")


@dataclass(frozen=True)
class CleanTrack:
    artist: str          # display artist (primary)
    title: str           # display title, variant segments kept
    base_title: str      # title without variant segments
    variant: str | None  # e.g. "live", "remix"
    canonical_key: str


def strip_accents(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def slugify(text: str) -> str:
    text = strip_accents(unicodedata.normalize("NFKC", text)).lower()
    text = text.replace("&", " and ").replace("'", "").replace("’", "")
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def artist_slug(artist: str) -> str:
    slug = slugify(artist)
    return slug.removeprefix("the_")


def _words(segment: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", strip_accents(segment).lower()))


def _classify(segment: str) -> tuple[str, str | None]:
    """Return ('variant', word) | ('noise', None) | ('keep', None) for a title segment."""
    words = _words(segment)
    for v in VARIANT_WORDS:
        if v in words:
            return "variant", v
    # Noise only if *every* word is noise/filler, so "(Taylor's Version)" is kept.
    if words and all(w in NOISE_WORDS or w in FILLER_WORDS or w.isdigit() for w in words):
        return "noise", None
    return "keep", None


def clean_spaces(text: str) -> str:
    return _WS.sub(" ", text).strip()


def clean_artist(artist: str) -> str:
    """Primary artist only: drop 'feat. X'. '&' and ',' are kept (band names)."""
    artist = _FEAT.sub("", artist)
    return clean_spaces(artist)


def clean_title(title: str) -> tuple[str, str, str | None]:
    """Return (display_title, base_title, variant)."""
    title = clean_spaces(unicodedata.normalize("NFKC", title))
    title = _FEAT.sub("", title)
    variant: str | None = None
    display = title
    base = title

    def handle_brackets(m: re.Match[str]) -> str:
        nonlocal variant
        kind, word = _classify(m.group(1))
        if kind == "variant":
            variant = variant or word
            return m.group(0)  # keep in display
        if kind == "noise":
            return ""
        return m.group(0)

    display = _BRACKETS.sub(handle_brackets, display)
    # Dash suffixes, e.g. "Song - Remastered 2011", "Song - Live at Wembley"
    while True:
        m = _DASH_SUFFIX.search(display)
        if not m:
            break
        kind, word = _classify(m.group(1))
        if kind == "noise":
            display = display[: m.start()]
        elif kind == "variant":
            variant = variant or word
            break
        else:
            break
    display = clean_spaces(display)

    # Base title: remove variant segments too
    base = _BRACKETS.sub(lambda m: "" if _classify(m.group(1))[0] != "keep" else m.group(0), display)
    m = _DASH_SUFFIX.search(base)
    if m and _classify(m.group(1))[0] == "variant":
        base = base[: m.start()]
    base = clean_spaces(base) or display
    return display, base, variant


def canonical_key(artist: str, base_title: str, variant: str | None = None) -> str:
    key = f"{artist_slug(artist)}::{slugify(base_title)}"
    return f"{key}__{variant}" if variant else key


def clean(artist: str, title: str) -> CleanTrack:
    a = clean_artist(artist)
    display, base, variant = clean_title(title)
    return CleanTrack(a, display, base, variant, canonical_key(a, base, variant))


def split_artist_title(text: str, allow_by: bool = False) -> tuple[str, str] | None:
    """Split 'Artist - Title' (or 'Title by Artist' when allow_by). None if no separator."""
    text = clean_spaces(text)
    for sep in _SEPARATORS:
        if sep in text:
            artist, title = text.split(sep, 1)
            if artist.strip() and title.strip():
                return artist.strip(), title.strip()
    if allow_by:
        m = re.match(r"^(.+?)\s+by\s+(.+)$", text, re.IGNORECASE)
        if m:
            return m.group(2).strip(), m.group(1).strip()
    return None


def channel_artist(channel: str) -> str:
    """'Radiohead - Topic' -> 'Radiohead', 'RadioheadVEVO' -> 'Radiohead'."""
    name = re.sub(r"\s*-\s*Topic$", "", channel.strip())
    name = re.sub(r"\s*VEVO$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\s*(Official|Music)$", "", name, flags=re.IGNORECASE)
    return clean_spaces(name)


def is_music_channel(channel: str) -> bool:
    c = channel.strip()
    return c.endswith(" - Topic") or "vevo" in c.lower()
