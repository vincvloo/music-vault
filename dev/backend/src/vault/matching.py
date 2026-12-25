"""Match incoming tracks to the catalog. See docs/ingestion-and-matching.md."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from rapidfuzz import fuzz, process

from . import db
from .normalize import CleanTrack, artist_slug, slugify

AUTO_MATCH = 92.0
REVIEW_MIN = 80.0
ARTIST_MIN = 90.0


@dataclass
class TrackInput:
    clean: CleanTrack
    album: str | None = None
    spotify_uri: str | None = None
    youtube_video_id: str | None = None
    duration_ms: int | None = None


@dataclass
class MatchResult:
    track_id: str
    method: str            # exact_id | canonical | alias | fuzzy | new
    confidence: float
    ambiguous_with: str | None = None  # candidate track for the review queue


def id_alias(spotify_uri: str | None = None, youtube_video_id: str | None = None) -> list[str]:
    keys = []
    if spotify_uri:
        keys.append(spotify_uri)
    if youtube_video_id:
        keys.append(f"yt:{youtube_video_id}")
    return keys


class Matcher:
    """Keeps an in-memory index of the catalog for fast fuzzy matching during an import."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self._by_artist: dict[str, list[tuple[str, str, str]]] = {}  # slug -> [(title_slug, variant, id)]
        self._artist_keys: list[str] = []
        for row in conn.execute("SELECT track_id, artist, canonical_key FROM tracks"):
            self._index(row["track_id"], row["artist"], row["canonical_key"])

    def _index(self, track_id: str, artist: str, key: str) -> None:
        title_part = key.split("::", 1)[1]
        title_slug, _, variant = title_part.partition("__")
        a = artist_slug(artist)
        if a not in self._by_artist:
            self._by_artist[a] = []
            self._artist_keys.append(a)
        self._by_artist[a].append((title_slug, variant, track_id))

    def known_artist(self, name: str | None) -> bool:
        """True if an artist with this name (exact slug) is already in the catalog."""
        return bool(name) and artist_slug(name) in self._by_artist

    def known(self, item: TrackInput) -> bool:
        """True if the item matches the catalog without creating anything (YouTube music filter)."""
        if any(self._alias(k) for k in id_alias(item.spotify_uri, item.youtube_video_id)):
            return True
        key = item.clean.canonical_key
        if self._by_key(key) or self._alias(key):
            return True
        _, score = self._fuzzy(item.clean)
        return score >= AUTO_MATCH

    # -- lookup helpers ---------------------------------------------------
    def _alias(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT track_id FROM track_aliases WHERE alias_key = ?", (key,)
        ).fetchone()
        return row[0] if row else None

    def _by_key(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT track_id FROM tracks WHERE canonical_key = ?", (key,)
        ).fetchone()
        return row[0] if row else None

    def add_alias(self, key: str, track_id: str, method: str, confidence: float) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO track_aliases(alias_key, track_id, match_method, confidence) "
            "VALUES (?, ?, ?, ?)",
            (key, track_id, method, confidence),
        )

    def _fuzzy(self, c: CleanTrack) -> tuple[str | None, float]:
        a_slug = artist_slug(c.artist)
        title_slug = slugify(c.base_title)
        variant = c.variant or ""
        artists = [a_slug] if a_slug in self._by_artist else []
        if not artists and self._by_artist:
            hits = process.extract(
                a_slug, self._artist_keys, scorer=fuzz.ratio,
                score_cutoff=ARTIST_MIN, limit=3,
            )
            artists = [h[0] for h in hits]
        best: tuple[str | None, float] = (None, 0.0)
        for art in artists:
            for t_slug, t_variant, tid in self._by_artist[art]:
                if t_variant != variant:
                    continue
                score = fuzz.token_sort_ratio(title_slug.replace("_", " "), t_slug.replace("_", " "))
                if score > best[1]:
                    best = (tid, score)
        return best

    def same_as(self, item: TrackInput, track_id: str) -> MatchResult:
        """The song is known from the play itself: remember this name and id for it."""
        key = item.clean.canonical_key
        if not self._by_key(key):
            self.add_alias(key, track_id, "canonical", 0.95)
        self._remember(item, track_id, "canonical", 0.95)
        return MatchResult(track_id, "canonical", 0.95)

    # -- main entry point -------------------------------------------------
    def match(self, item: TrackInput) -> MatchResult:
        c = item.clean
        # 1. platform ids
        for key in id_alias(item.spotify_uri, item.youtube_video_id):
            tid = self._alias(key)
            if tid:
                self._enrich(tid, item)
                return MatchResult(tid, "exact_id", 1.0)
        # 2. canonical key (directly or through a remembered alias)
        tid = self._by_key(c.canonical_key) or self._alias(c.canonical_key)
        if tid:
            self._remember(item, tid, "canonical", 0.95)
            return MatchResult(tid, "canonical", 0.95)
        # 3. fuzzy
        cand, score = self._fuzzy(c)
        if cand and score >= AUTO_MATCH:
            self.add_alias(c.canonical_key, cand, "fuzzy", score / 100)
            self._remember(item, cand, "fuzzy", score / 100)
            return MatchResult(cand, "fuzzy", score / 100)
        # 4. new track (flagged for review when a close candidate exists)
        tid = self.create_track(item)
        ambiguous = cand if cand and score >= REVIEW_MIN else None
        return MatchResult(tid, "new", 1.0, ambiguous_with=ambiguous)

    def _remember(self, item: TrackInput, tid: str, method: str, conf: float) -> None:
        for key in id_alias(item.spotify_uri, item.youtube_video_id):
            self.add_alias(key, tid, method, conf)
        self._enrich(tid, item)

    def _enrich(self, tid: str, item: TrackInput) -> None:
        """Fill missing ids/metadata on an existing track; never overwrite."""
        self.conn.execute(
            """UPDATE tracks SET
                 spotify_uri      = COALESCE(spotify_uri, ?),
                 youtube_video_id = COALESCE(youtube_video_id, ?),
                 album            = COALESCE(album, ?),
                 duration_ms      = COALESCE(duration_ms, ?)
               WHERE track_id = ?""",
            (item.spotify_uri, item.youtube_video_id, item.album, item.duration_ms, tid),
        )

    def create_track(self, item: TrackInput) -> str:
        c = item.clean
        tid = db.new_id()
        self.conn.execute(
            """INSERT INTO tracks(track_id, title, artist, album, canonical_key, duration_ms,
                 spotify_uri, youtube_video_id, search_fallback, created_at_utc)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (tid, c.title, c.artist, item.album, c.canonical_key, item.duration_ms,
             item.spotify_uri, item.youtube_video_id, f"{c.artist} {c.title}", db.utc_now()),
        )
        for key in id_alias(item.spotify_uri, item.youtube_video_id):
            self.add_alias(key, tid, "exact_id", 1.0)
        self._index(tid, c.artist, c.canonical_key)
        return tid


def merge_tracks(conn: sqlite3.Connection, keep_id: str, drop_id: str) -> None:
    """Merge drop_id into keep_id (review queue 'Same track'). Plays, aliases, love and
    memories move over; plays that would collide with an existing one are dropped."""
    if keep_id == drop_id:
        return
    drop = conn.execute("SELECT * FROM tracks WHERE track_id = ?", (drop_id,)).fetchone()
    if drop is None:
        return
    with conn:
        conn.execute("UPDATE OR IGNORE plays SET track_id = ? WHERE track_id = ?", (keep_id, drop_id))
        conn.execute(
            "UPDATE staging_raw SET play_id = NULL WHERE play_id IN "
            "(SELECT play_id FROM plays WHERE track_id = ?)", (drop_id,))
        conn.execute("DELETE FROM plays WHERE track_id = ?", (drop_id,))
        conn.execute("UPDATE OR IGNORE track_aliases SET track_id = ? WHERE track_id = ?", (keep_id, drop_id))
        conn.execute(
            "INSERT OR IGNORE INTO track_aliases(alias_key, track_id, match_method, confidence) "
            "VALUES (?, ?, 'manual', 1.0)", (drop["canonical_key"], keep_id))
        conn.execute("UPDATE OR IGNORE track_memories SET track_id = ? WHERE track_id = ?", (keep_id, drop_id))
        conn.execute("UPDATE OR IGNORE track_tags SET track_id = ? WHERE track_id = ?", (keep_id, drop_id))
        conn.execute("UPDATE OR IGNORE track_artists SET track_id = ? WHERE track_id = ?", (keep_id, drop_id))
        for table, column in (("playlist_tracks", "track_id"), ("version_choices", "track_id"), ("version_choices", "same_as")):
            conn.execute(f"UPDATE OR IGNORE {table} SET {column} = ? WHERE {column} = ?", (keep_id, drop_id))
        conn.execute("DELETE FROM version_choices WHERE track_id = same_as")
        # The kept song's own styles win; it inherits the other's only if it had none.
        if not conn.execute("SELECT 1 FROM track_styles WHERE track_id = ?", (keep_id,)).fetchone():
            conn.execute("UPDATE track_styles SET track_id = ? WHERE track_id = ?", (keep_id, drop_id))
        # Love: keep the existing love row if any, otherwise move it over.
        conn.execute("UPDATE OR IGNORE track_love SET track_id = ? WHERE track_id = ?", (keep_id, drop_id))
        conn.execute("UPDATE OR IGNORE love_proposals SET track_id = ? WHERE track_id = ?", (keep_id, drop_id))
        conn.execute(
            """UPDATE tracks SET
                 spotify_uri = COALESCE(spotify_uri, ?), youtube_video_id = COALESCE(youtube_video_id, ?),
                 album = COALESCE(album, ?), duration_ms = COALESCE(duration_ms, ?),
                 release_year_source = CASE WHEN release_year IS NULL THEN ? ELSE release_year_source END,
                 release_year = COALESCE(release_year, ?)
               WHERE track_id = ?""",
            (drop["spotify_uri"], drop["youtube_video_id"], drop["album"], drop["duration_ms"],
             drop["release_year_source"], drop["release_year"], keep_id))
        conn.execute("UPDATE staging_raw SET candidate_track_id = NULL WHERE candidate_track_id = ?", (drop_id,))
        for table in ("track_aliases", "track_memories", "track_tags", "track_artists", "track_styles", "track_style_check",
                      "track_style_suggestions", "track_love", "love_proposals", "playlist_tracks", "version_choices"):
            conn.execute(f"DELETE FROM {table} WHERE track_id = ?", (drop_id,))
        conn.execute("DELETE FROM tracks WHERE track_id = ?", (drop_id,))
