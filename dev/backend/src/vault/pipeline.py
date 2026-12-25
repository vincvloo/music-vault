"""Import pipeline: parser records -> staging_raw -> match -> dedupe -> plays.
See docs/ingestion-and-matching.md."""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from . import credits, db, listening, proposals
from . import styles as style_list
from .dedupe import export_twin, find_duplicate, merge_into
from .matching import Matcher, TrackInput, merge_tracks
from .normalize import artist_slug, channel_artist, clean
from .parsers import excel_legacy, listenbrainz, spotify, youtube_html, youtube_takeout
from .parsers.base import LoveRecord, PlayRecord

COMMIT_EVERY = 1000
PLATFORM_FAMILY = {"spotify": ("spotify",), "youtube": ("youtube", "youtube_music")}


@dataclass
class ImportReport:
    source_type: str
    run_id: str = ""
    records_in: int = 0
    plays_added: int = 0
    duplicates_skipped: int = 0
    already_imported: int = 0
    non_music: int = 0
    ignored_channels: int = 0   # videos of channels you marked "Not music"
    music_by_category: int = 0  # videos YouTube files under Music
    ignored_by_category: int = 0  # videos in a clearly non-music YouTube category
    review: int = 0
    loved: int = 0
    gap_detected: bool = False
    first_play: str | None = None
    last_play: str | None = None
    account: str | None = None
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


# ---------------------------------------------------------------- helpers
DEFAULT_ACCOUNT = "Main"


def clean_account(name: str | None) -> str:
    name = " ".join((name or "").split())[:40]
    return name or DEFAULT_ACCOUNT


def _start_run(conn: sqlite3.Connection, source_type: str, trigger: str, account: str | None = None) -> str:
    run_id = db.new_id()
    conn.execute(
        "INSERT INTO sync_runs(run_id, source_type, trigger, started_at_utc, account) VALUES (?, ?, ?, ?, ?)",
        (run_id, source_type, trigger, db.utc_now(), account),
    )
    return run_id


def _account_of(conn, staging_id: str) -> str:
    """A play belongs to the account of the import that brought its raw record in, even when
    it's created later (a channel approved in Review, a second pass)."""
    row = conn.execute("SELECT s.account FROM staging_raw st JOIN sync_runs s ON s.run_id = st.import_batch_id "
                       "WHERE st.staging_id = ?", (staging_id,)).fetchone()
    return (row[0] if row else None) or DEFAULT_ACCOUNT


def _finish_run(conn: sqlite3.Connection, r: ImportReport, status: str = "ok") -> None:
    conn.execute(
        """UPDATE sync_runs SET finished_at_utc = ?, status = ?, records_in = ?, plays_added = ?,
             duplicates_skipped = ?, gap_detected = ?, notes = ? WHERE run_id = ?""",
        (db.utc_now(), status, r.records_in, r.plays_added, r.duplicates_skipped + r.already_imported,
         int(r.gap_detected), "; ".join(r.notes) or None, r.run_id),
    )
    conn.execute(
        """INSERT INTO sync_sources(source_type, last_success_at_utc, last_event_at_utc)
           VALUES (?, ?, ?)
           ON CONFLICT(source_type) DO UPDATE SET
             last_success_at_utc = excluded.last_success_at_utc,
             last_event_at_utc = MAX(COALESCE(last_event_at_utc, ''), COALESCE(excluded.last_event_at_utc, '')),
             last_error = NULL""",
        (r.source_type, db.utc_now(), r.last_play),
    )


def _stage(conn, source_type, key, payload_json, run_id) -> str | None:
    """Insert into staging_raw; returns staging_id, or None if this record was already imported."""
    sid = db.new_id()
    cur = conn.execute(
        """INSERT OR IGNORE INTO staging_raw(staging_id, source_type, source_event_key, import_batch_id,
             payload_json, ingested_at_utc) VALUES (?, ?, ?, ?, ?, ?)""",
        (sid, source_type, key, run_id, payload_json, db.utc_now()),
    )
    return sid if cur.rowcount else None


def _set_status(conn, sid, status, *, play_id=None, confidence=None, candidate=None) -> None:
    conn.execute(
        """UPDATE staging_raw SET processing_status = ?, play_id = ?, confidence_score = ?,
             candidate_track_id = ? WHERE staging_id = ?""",
        (status, play_id, confidence, candidate, sid),
    )


def channel_whitelist(conn) -> set[str]:
    return set(json.loads(db.get_setting(conn, "youtube_channel_whitelist", "[]")))


def channel_blocklist(conn) -> set[str]:
    """Channels you marked "Not music": their new videos are ignored without asking again."""
    return set(json.loads(db.get_setting(conn, "youtube_channel_blocklist", "[]")))


# YouTube's video categories (videoCategories.list). 10 = Music.
MUSIC_CATEGORY = 10
CATEGORY_NAMES = {
    1: "Film & Animation", 2: "Autos & Vehicles", 10: "Music", 15: "Pets & Animals", 17: "Sports",
    19: "Travel & Events", 20: "Gaming", 22: "People & Blogs", 23: "Comedy", 24: "Entertainment",
    25: "News & Politics", 26: "Howto & Style", 27: "Education", 28: "Science & Technology",
    29: "Nonprofits & Activism", 30: "Movies", 43: "Shows", 44: "Trailers",
}
# Set aside without asking. Entertainment, People & Blogs, Comedy, Film... often hold music
# (covers, small artists, clips), so those stay in Review.
NON_MUSIC_CATEGORIES = (2, 15, 17, 19, 20, 25, 26, 27, 28, 29, 44)
AUTO_IGNORE_SETTING = "youtube_auto_ignore_categories"


def _mark_music_category(conn, sid: str) -> None:
    conn.execute("UPDATE staging_raw SET auto_reason = 'music_category' WHERE staging_id = ?", (sid,))



def auto_ignored_categories(conn) -> set[int]:
    return set(json.loads(db.get_setting(conn, AUTO_IGNORE_SETTING, json.dumps(NON_MUSIC_CATEGORIES))))


def video_category(conn, video_id: str | None) -> int | None:
    if not video_id:
        return None
    row = conn.execute("SELECT category_id FROM video_durations WHERE video_id = ?", (video_id,)).fetchone()
    return row[0] if row else None


def _save_list(conn, key: str, channels: set[str]) -> None:
    db.set_setting(conn, key, json.dumps(sorted(channels), ensure_ascii=False))


def _latest_play(conn, platforms: tuple[str, ...]) -> str | None:
    q = ",".join("?" * len(platforms))
    return conn.execute(
        f"SELECT MAX(played_at_utc) FROM plays WHERE platform IN ({q})", platforms
    ).fetchone()[0]


# ---------------------------------------------------------------- plays
def _is_complete(ms: int | None, duration: int | None) -> int | None:
    if ms is None:
        return None
    if ms >= 30_000:
        return 1
    if duration and ms >= duration / 2:
        return 1
    return 0


def process_play(conn, matcher: Matcher, rec: PlayRecord, sid: str, r: ImportReport,
                 whitelist: set[str], force_music: bool = False, blocklist: frozenset[str] | set[str] = frozenset(),
                 ignore_categories: frozenset[int] | set[int] = frozenset()) -> None:
    c = clean(rec.artist, rec.title)
    item = TrackInput(c, rec.album, rec.spotify_uri, rec.youtube_video_id, rec.duration_ms)

    if rec.music == "candidate" and not force_music:
        # Music if: trusted channel, the track is already known, or the channel is the
        # official channel of an artist already in the catalog (e.g. "orelsan").
        known = (rec.channel in whitelist) or matcher.known(item) \
            or matcher.known_artist(channel_artist(rec.channel or ""))
        if not known and rec.channel and rec.channel in blocklist:
            _set_status(conn, sid, "ignored_channel")
            r.ignored_channels += 1
            return
        if not known:   # YouTube's own category, when the video was looked up already
            category = video_category(conn, rec.youtube_video_id)
            if category == MUSIC_CATEGORY and rec.channel:   # no channel: usually an ad
                known = True
                r.music_by_category += 1
                _mark_music_category(conn, sid)
            elif category in ignore_categories:
                _set_status(conn, sid, "ignored_category")
                r.ignored_by_category += 1
                return
        if not known:
            _set_status(conn, sid, "non_music_candidate")
            r.non_music += 1
            return

    twin = export_twin(conn, rec.source_type, rec.played_at_utc, rec.ms_played, c.canonical_key)
    m = matcher.same_as(item, twin["track_id"]) if twin else matcher.match(item)
    new = {
        "source_type": rec.source_type, "ms_played": rec.ms_played,
        "is_complete": _is_complete(rec.ms_played, rec.duration_ms), "skipped": rec.skipped,
        "device_type": rec.device_type, "conn_country": rec.conn_country,
        "timestamp_precision": rec.precision, "played_at_utc": rec.played_at_utc,
    }
    span = rec.duration_ms if rec.source_type == "listenbrainz" else rec.ms_played
    dup = twin or find_duplicate(conn, m.track_id, rec.platform, rec.played_at_utc, rec.precision, rec.source_type, span)
    if dup is not None:
        merge_into(conn, dup, new)
        play_id = dup["play_id"]
        r.duplicates_skipped += 1
    else:
        play_id = db.new_id()
        conn.execute(
            """INSERT INTO plays(play_id, track_id, platform, source_type, device_type, played_at_utc,
                 timestamp_precision, ms_played, is_complete, skipped, conn_country, account)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (play_id, m.track_id, rec.platform, rec.source_type, rec.device_type, rec.played_at_utc,
             rec.precision, rec.ms_played, new["is_complete"], rec.skipped, rec.conn_country,
             _account_of(conn, sid)),
        )
        r.plays_added += 1
    credits.record(conn, m.track_id, rec.artist, rec.title, rec.payload)
    if m.ambiguous_with:
        _set_status(conn, sid, "ambiguous_review", play_id=play_id, confidence=m.confidence,
                    candidate=m.ambiguous_with)
        r.review += 1
    else:
        _set_status(conn, sid, "processed", play_id=play_id, confidence=m.confidence)


def import_plays(conn: sqlite3.Connection, records: Iterable[PlayRecord], source_type: str,
                 trigger: str = "file_import", account: str | None = None) -> ImportReport:
    r = ImportReport(source_type)
    r.account = clean_account(account)
    r.run_id = _start_run(conn, source_type, trigger, r.account)
    family = PLATFORM_FAMILY["spotify" if source_type.startswith("spotify") or source_type == "listenbrainz" else "youtube"]
    latest_before = _latest_play(conn, family)
    matcher = Matcher(conn)
    whitelist = channel_whitelist(conn)
    blocklist = channel_blocklist(conn)
    ignore_categories = auto_ignored_categories(conn)

    for rec in records:
        r.records_in += 1
        if r.first_play is None or rec.played_at_utc < r.first_play:
            r.first_play = rec.played_at_utc
        if r.last_play is None or rec.played_at_utc > r.last_play:
            r.last_play = rec.played_at_utc
        sid = _stage(conn, rec.source_type, rec.source_event_key, rec.payload_json(), r.run_id)
        if sid is None:
            r.already_imported += 1
            continue
        process_play(conn, matcher, rec, sid, r, whitelist, blocklist=blocklist, ignore_categories=ignore_categories)
        if r.records_in % COMMIT_EVERY == 0:
            conn.commit()

    if r.non_music:
        recheck_candidates(conn, matcher, r, whitelist)
    if r.plays_added:
        credits.fix_collaborations(conn)   # "A x B" tracks get their main artist
    if r.ignored_channels:
        r.notes.append(f"{r.ignored_channels} videos from channels you marked “Not music” were ignored")
    if r.music_by_category:
        r.notes.append(f"{r.music_by_category} videos imported because YouTube files them under Music")
    if r.ignored_by_category:
        r.notes.append(f"{r.ignored_by_category} videos set aside: YouTube files them under a non-music category")

    # Gap check (D13): the new data starts after everything we had -> plays may be missing.
    if latest_before and r.first_play and r.first_play > latest_before:
        r.gap_detected = True
        r.notes.append(
            f"Gap: vault had plays up to {latest_before}, this import starts at {r.first_play}. "
            "Request a full export to fill it."
        )
    _finish_run(conn, r)
    conn.commit()
    listening.estimate(conn)   # new plays change the gaps around them
    proposals.refresh(conn)
    return r


def recheck_candidates(conn, matcher: Matcher, r: ImportReport, whitelist: set[str]) -> None:
    """Second pass: history is read newest-first, so an artist's channel may be seen before the
    artist is known. Re-check set-aside videos until nothing more is recognised."""
    while True:
        rows = conn.execute(
            """SELECT staging_id, source_type, payload_json FROM staging_raw
               WHERE processing_status = 'non_music_candidate'""").fetchall()
        changed = 0
        for row in rows:
            rec = _reparse(row["source_type"], json.loads(row["payload_json"]))
            if rec is None:
                continue
            item = TrackInput(clean(rec.artist, rec.title), youtube_video_id=rec.youtube_video_id)
            if (rec.channel in whitelist or matcher.known(item)
                    or matcher.known_artist(channel_artist(rec.channel or ""))):
                process_play(conn, matcher, rec, row["staging_id"], r, whitelist, force_music=True)
                r.non_music -= 1
                changed += 1
        conn.commit()
        if not changed:
            return


# ---------------------------------------------------------------- Excel
def _love(conn, track_id: str, rec: LoveRecord) -> None:
    conn.execute(
        """INSERT INTO track_love(track_id, is_loved, loved_at_utc, source_of_love,
             legacy_appearance_count, legacy_diff_years)
           VALUES (?, 1, ?, 'excel_import', ?, ?)
           ON CONFLICT(track_id) DO UPDATE SET
             is_loved = 1,
             legacy_appearance_count = COALESCE(excluded.legacy_appearance_count, legacy_appearance_count),
             legacy_diff_years = COALESCE(excluded.legacy_diff_years, legacy_diff_years)""",
        (track_id, db.utc_now(), rec.appearance_count, rec.diff_years),
    )
    conn.execute("DELETE FROM love_proposals WHERE track_id = ?", (track_id,))


def import_love(conn: sqlite3.Connection, records: Iterable[LoveRecord],
                trigger: str = "file_import") -> ImportReport:
    r = ImportReport("excel_legacy")
    r.run_id = _start_run(conn, "excel_legacy", trigger)
    matcher = Matcher(conn)
    memories = _MemoryBook(conn)
    artist_styles: dict[str, list[str]] = {}
    tags_added = links_matched = 0
    for rec in records:
        r.records_in += 1
        extra = rec.extra or {}
        payload = json.dumps({"raw_text": rec.raw_text, "appearance_count": rec.appearance_count,
                              "diff_years": rec.diff_years, "row": rec.payload, "extra": extra},
                             ensure_ascii=False)
        sid = _stage(conn, "excel_legacy", rec.source_event_key, payload, r.run_id)
        if sid is None:
            # Re-import of an updated sheet: refresh song info, memories and tags,
            # but never re-love a song that was un-loved in the app.
            r.already_imported += 1
            row = conn.execute(
                "SELECT staging_id, json_extract(payload_json, '$.track_id') AS tid FROM staging_raw "
                "WHERE source_event_key = ?", (rec.source_event_key,)).fetchone()
            tid = row["tid"] if row else None
            if tid is None and rec.artist and rec.title:
                tid = matcher.match(_love_input(rec)).track_id
            if tid:
                conn.execute("UPDATE staging_raw SET payload_json = json_set(?, '$.track_id', ?) "
                             "WHERE staging_id = ?", (payload, tid, row["staging_id"]))
                tags_added += _apply_extra(conn, tid, extra, memories)
                _collect_styles(artist_styles, rec, extra)
            continue
        if not rec.artist or not rec.title:
            _set_status(conn, sid, "ambiguous_review")
            r.review += 1
            continue
        item = _love_input(rec)
        m = matcher.match(item)
        if m.method == "exact_id":
            links_matched += 1
        _love(conn, m.track_id, rec)
        tags_added += _apply_extra(conn, m.track_id, extra, memories)
        _collect_styles(artist_styles, rec, extra)
        r.loved += 1
        conn.execute("UPDATE staging_raw SET payload_json = json_set(payload_json, '$.track_id', ?) "
                     "WHERE staging_id = ?", (m.track_id, sid))
        if m.ambiguous_with:
            _set_status(conn, sid, "ambiguous_review", confidence=m.confidence, candidate=m.ambiguous_with)
            r.review += 1
        else:
            _set_status(conn, sid, "processed", confidence=m.confidence)
    styled = _apply_artist_styles(conn, artist_styles)
    if links_matched:
        r.notes.append(f"{links_matched} songs matched exactly through their YouTube/Spotify link")
    if memories.created or memories.linked:
        r.notes.append(f"{memories.created} memories created, {memories.linked} song–memory links")
    if tags_added:
        r.notes.append(f"{tags_added} language / playlist / chord labels")
    if styled:
        r.notes.append(f"styles set on {styled} tracks from {len(artist_styles)} artists")
    _finish_run(conn, r)
    conn.commit()
    proposals.refresh(conn)
    return r


def _love_input(rec: LoveRecord) -> TrackInput:
    extra = rec.extra or {}
    return TrackInput(clean(rec.artist or "", rec.title or ""), album=extra.get("album"),
                      youtube_video_id=extra.get("youtube_video_id"), spotify_uri=extra.get("spotify_uri"))


class _MemoryBook:
    """Finds a memory by title (case/accent-insensitive) or creates it."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn, self.created, self.linked = conn, 0, 0
        self.by_key = {excel_legacy._fold(row["title"]): row["memory_id"]
                       for row in conn.execute("SELECT memory_id, title FROM memories")}

    def link(self, track_id: str, title: str) -> None:
        key = excel_legacy._fold(title)
        mid = self.by_key.get(key)
        if mid is None:
            mid, now = db.new_id(), db.utc_now()
            self.conn.execute(
                "INSERT INTO memories(memory_id, title, notes, created_at_utc, updated_at_utc) "
                "VALUES (?, ?, ?, ?, ?)", (mid, title, "From your Excel sheet", now, now))
            self.by_key[key] = mid
            self.created += 1
        cur = self.conn.execute("INSERT OR IGNORE INTO track_memories(track_id, memory_id) VALUES (?, ?)",
                                (track_id, mid))
        self.linked += cur.rowcount


def _apply_extra(conn: sqlite3.Connection, track_id: str, extra: dict, memories: _MemoryBook) -> int:
    """Song info from the sheet: fills what's missing, never overwrites. Returns new labels."""
    conn.execute("UPDATE tracks SET album = COALESCE(album, ?), "
                 "release_year_source = CASE WHEN release_year IS NULL AND ? IS NOT NULL THEN 'excel' "
                 "ELSE release_year_source END, release_year = COALESCE(release_year, ?) WHERE track_id = ?",
                 (extra.get("album"), extra.get("year"), extra.get("year"), track_id))
    for title in extra.get("memories", []):
        memories.link(track_id, title)
    added = 0
    for kind, values in extra.get("tags", {}).items():
        for value in values:
            added += conn.execute(
                "INSERT OR IGNORE INTO track_tags(track_id, kind, value, source) VALUES (?, ?, ?, 'excel')",
                (track_id, kind, value)).rowcount
    return added


def _collect_styles(acc: dict[str, list[str]], rec: LoveRecord, extra: dict) -> None:
    if extra.get("styles") and rec.artist:
        acc.setdefault(artist_slug(rec.artist), extra["styles"])


def _apply_artist_styles(conn: sqlite3.Connection, artist_styles: dict[str, list[str]]) -> int:
    """The sheet's style is per artist: store it as that artist's tags, then restyle tracks
    (see styles.py: your sheet wins over MusicBrainz and AI, a style set in the app wins over all)."""
    for key, tags in artist_styles.items():
        conn.execute("DELETE FROM artist_tags WHERE artist_key = ? AND source = 'excel'", (key,))
        conn.executemany("INSERT OR IGNORE INTO artist_tags(artist_key, source, tag, weight) VALUES (?, 'excel', ?, ?)",
                         [(key, t, 1.0 / (i + 1)) for i, t in enumerate(tags)])
    style_list.apply(conn)
    return sum(1 for row in conn.execute("SELECT artist FROM tracks WHERE style_source = 'excel'")
               if artist_slug(row["artist"]) in artist_styles)


# ---------------------------------------------------------------- detection
@dataclass
class Detected:
    kind: str           # youtube | youtube_html | spotify | excel
    name: str
    data: object        # parsed JSON, or Path for Excel


class NothingToImport(ValueError):
    """No supported file was found. `skipped` lists (file, reason) for every file looked at."""

    def __init__(self, source: str, skipped: list[tuple[str, str]]):
        self.source, self.skipped = source, skipped
        super().__init__(self.describe())

    def describe(self, source: str | None = None, limit: int = 15) -> str:
        head = f"Nothing to import in {source or self.source}."
        if not self.skipped:
            return head + " It contains no files."
        lines = [f"• {name} — {why}" for name, why in self.skipped[:limit]]
        if len(self.skipped) > limit:
            lines.append(f"• … and {len(self.skipped) - limit} more")
        return head + " Files found:\n" + "\n".join(lines)


SKIP_UNKNOWN = "not a format the vault reads (.json, .html, .zip, .xlsx)"


def _iter_inputs(path: Path, skipped: list[tuple[str, str]]) -> Iterator[Detected]:
    if path.is_dir():
        for p in sorted(path.rglob("*")):
            if p.is_file():
                yield from _iter_inputs(p, skipped)
        return
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        yield Detected("excel", path.name, path)
    elif suffix == ".json":
        yield from _detect_json(path.name, path.read_bytes(), skipped)
    elif suffix == ".html":
        yield from _detect_html(path.name, path.read_bytes(), skipped)
    elif suffix == ".zip":
        try:
            z = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            skipped.append((path.name, "not a valid .zip (incomplete download?)"))
            return
        with z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                n = info.filename.lower()
                if n.endswith(".json"):
                    yield from _detect_json(info.filename, z.read(info), skipped)
                elif n.endswith(".html"):
                    yield from _detect_html(info.filename, z.read(info), skipped)
                elif n.endswith((".xlsx", ".xlsm")):
                    yield Detected("excel", info.filename, io.BytesIO(z.read(info)))
                else:
                    skipped.append((info.filename, SKIP_UNKNOWN))
    else:
        skipped.append((path.name, SKIP_UNKNOWN))


def _detect_html(name: str, raw: bytes, skipped: list[tuple[str, str]]) -> Iterator[Detected]:
    if youtube_html.looks_like(name, raw):
        yield Detected("youtube_html", name, raw)
    elif b"outer-cell" in raw[:200_000]:
        skipped.append((name, "Takeout HTML, but not the watch history (only watch-history.html is read)"))
    else:
        skipped.append((name, "HTML, but not a YouTube watch history"))


def _detect_json(name: str, raw: bytes, skipped: list[tuple[str, str]]) -> Iterator[Detected]:
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        skipped.append((name, "not valid JSON (damaged file?)"))
        return
    if youtube_takeout.looks_like(data):
        yield Detected("youtube", name, data)
    elif spotify.is_extended(data) or spotify.is_account_data(data):
        yield Detected("spotify", name, data)
    else:
        skipped.append((name, "JSON, but not a YouTube or Spotify listening history"))


def import_path(conn: sqlite3.Connection, path: Path, account: str | None = None,
                youtube_source: str = "youtube_takeout", trigger: str = "file_import") -> list[tuple[str, ImportReport]]:
    """Import a file, folder or zip. Spotify and YouTube are imported before Excel so Excel rows
    find their existing tracks (see docs). youtube_source: youtube_portability for the Google sync."""
    skipped: list[tuple[str, str]] = []
    found = list(_iter_inputs(Path(path), skipped))
    if not found:
        raise NothingToImport(Path(path).name, skipped)
    order = {"spotify": 0, "youtube": 1, "youtube_html": 1, "excel": 2}
    results = []
    for d in sorted(found, key=lambda d: order[d.kind]):
        if d.kind == "youtube":
            rep = import_plays(conn, youtube_takeout.parse_entries(d.data, youtube_source), youtube_source,
                               trigger=trigger, account=account)
        elif d.kind == "youtube_html":
            records, stats = youtube_html.parse_html(d.data)
            rep = import_plays(conn, records, youtube_source, trigger=trigger, account=account)
            if stats["unreadable_dates"]:
                rep.notes.append(f"{stats['unreadable_dates']} entries skipped: date format not recognised")
        elif d.kind == "spotify":
            if spotify.is_extended(d.data):
                rep = import_plays(conn, spotify.parse_extended(d.data), "spotify_extended", account=account)
            else:
                rep = import_plays(conn, spotify.parse_account_data(d.data), "spotify_account_data", account=account)
        else:
            rep = import_love(conn, excel_legacy.parse_file(d.data))
        results.append((d.name, rep))
    return results


# ---------------------------------------------------------------- review actions
def _reparse(source_type: str, payload: dict) -> PlayRecord | None:
    if source_type in ("youtube_takeout", "youtube_portability"):
        recs = list(youtube_takeout.parse_entries([payload], source_type))
    elif source_type == "spotify_extended":
        recs = list(spotify.parse_extended([payload]))
    elif source_type == "spotify_account_data":
        recs = list(spotify.parse_account_data([payload]))
    elif source_type == "listenbrainz":
        recs = list(listenbrainz.parse_listens([payload]))
    else:
        return None
    return recs[0] if recs else None


def review_items(conn: sqlite3.Connection, limit: int = 200) -> list[dict]:
    rows = conn.execute(
        """SELECT s.staging_id, s.source_type, s.payload_json, s.confidence_score,
                  s.candidate_track_id, p.track_id AS play_track_id
           FROM staging_raw s LEFT JOIN plays p ON p.play_id = s.play_id
           WHERE s.processing_status = 'ambiguous_review'
           ORDER BY s.ingested_at_utc LIMIT ?""", (limit,)).fetchall()
    out = []
    for row in rows:
        payload = json.loads(row["payload_json"])
        track_id = row["play_track_id"] or payload.get("track_id")
        out.append({
            "staging_id": row["staging_id"],
            "source_type": row["source_type"],
            "raw_text": payload.get("raw_text") or payload.get("title") or payload.get("master_metadata_track_name"),
            "track": _track_brief(conn, track_id),
            "candidate": _track_brief(conn, row["candidate_track_id"]),
            "confidence": row["confidence_score"],
        })
    return out


def _track_brief(conn, track_id: str | None) -> dict | None:
    if not track_id:
        return None
    t = conn.execute("SELECT track_id, artist, title FROM tracks WHERE track_id = ?", (track_id,)).fetchone()
    return dict(t) if t else None


def resolve_review(conn: sqlite3.Connection, staging_id: str, action: str,
                   artist: str | None = None, title: str | None = None) -> None:
    """action: same | different | ignore | fix (Excel rows: give artist + title)."""
    row = conn.execute("SELECT * FROM staging_raw WHERE staging_id = ?", (staging_id,)).fetchone()
    if row is None:
        raise KeyError(staging_id)
    payload = json.loads(row["payload_json"])
    play_track = None
    if row["play_id"]:
        p = conn.execute("SELECT track_id FROM plays WHERE play_id = ?", (row["play_id"],)).fetchone()
        play_track = p[0] if p else None
    track_id = play_track or payload.get("track_id")

    if action == "same" and row["candidate_track_id"] and track_id:
        merge_tracks(conn, row["candidate_track_id"], track_id)
        _set_status(conn, staging_id, "processed", confidence=1.0)
    elif action == "different":
        _set_status(conn, staging_id, "processed", play_id=row["play_id"], confidence=1.0)
    elif action == "ignore":
        if row["play_id"]:
            pid = row["play_id"]
            conn.execute("UPDATE staging_raw SET play_id = NULL WHERE play_id = ?", (pid,))
            conn.execute("DELETE FROM plays WHERE play_id = ?", (pid,))
        _set_status(conn, staging_id, "ignored")
    elif action == "fix" and row["source_type"] == "excel_legacy" and artist and title:
        m = Matcher(conn).match(TrackInput(clean(artist, title)))
        rec = LoveRecord(row["source_event_key"], {}, artist, title,
                         payload.get("appearance_count"), payload.get("diff_years"))
        _love(conn, m.track_id, rec)
        _set_status(conn, staging_id, "processed", confidence=1.0)
    else:
        raise ValueError(f"Unsupported action {action!r} for this item")
    conn.commit()
    proposals.refresh(conn)


def non_music_channels(conn: sqlite3.Connection, limit: int = 100) -> list[dict]:
    rows = conn.execute(
        """SELECT json_extract(payload_json, '$.subtitles[0].name') AS channel, COUNT(*) AS n,
                  MAX(json_extract(payload_json, '$.title')) AS example
           FROM staging_raw WHERE processing_status = 'non_music_candidate'
           GROUP BY channel ORDER BY n DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(r) for r in rows]


def review_totals(conn: sqlite3.Connection) -> dict:
    """Whole counts for the Review lists, which only send their first rows."""
    matches = conn.execute("SELECT COUNT(*) FROM staging_raw WHERE processing_status = 'ambiguous_review'").fetchone()[0]
    channels, videos = conn.execute(
        """SELECT COUNT(DISTINCT COALESCE(json_extract(payload_json, '$.subtitles[0].name'), '')), COUNT(*)
           FROM staging_raw WHERE processing_status = 'non_music_candidate'""").fetchone()
    return {"matches": matches, "channels": channels, "channel_videos": videos}


# ------------------------------------------------------------------ YouTube categories
@dataclass
class CategorySort:
    music: int = 0       # imported: YouTube files them under Music
    ignored: int = 0     # set aside: a clearly non-music category


def _candidates_with_category(conn, status: str) -> Iterator[tuple[sqlite3.Row, PlayRecord, int | None]]:
    rows = conn.execute("SELECT staging_id, source_type, payload_json FROM staging_raw WHERE processing_status = ?",
                        (status,)).fetchall()
    for row in rows:
        rec = _reparse(row["source_type"], json.loads(row["payload_json"]))
        if rec is not None:
            yield row, rec, video_category(conn, rec.youtube_video_id)


def sort_by_category(conn: sqlite3.Connection) -> CategorySort:
    """Sort the videos waiting in Review with YouTube's own category, once it has been fetched
    (listening.fetch_durations): Music is imported, clearly non-music categories are set aside."""
    out = CategorySort()
    ignore = auto_ignored_categories(conn)
    matcher = None
    r = ImportReport("youtube_takeout")
    for row, rec, category in _candidates_with_category(conn, "non_music_candidate"):
        if category == MUSIC_CATEGORY and rec.channel:   # no channel: usually an ad
            matcher = matcher or Matcher(conn)
            process_play(conn, matcher, rec, row["staging_id"], r, set(), force_music=True)
            _mark_music_category(conn, row["staging_id"])
            out.music += 1
        elif category in ignore:
            _set_status(conn, row["staging_id"], "ignored_category")
            out.ignored += 1
    conn.commit()
    if out.music:
        credits.fix_collaborations(conn)
        proposals.refresh(conn)
    return out


def refresh_youtube(conn: sqlite3.Connection, key: str) -> tuple[listening.FetchReport, CategorySort]:
    """Fetch new video lengths and categories, sort Review with them, re-estimate listening time."""
    rep = listening.fetch_durations(conn, key)
    sort = sort_by_category(conn)
    listening.apply_release_years(conn)
    listening.estimate(conn)
    return rep, sort


def ignored_categories(conn: sqlite3.Connection) -> list[dict]:
    """Categories set aside automatically, with how many of your videos each holds."""
    counts: dict[int, int] = {}
    for _, _, category in _candidates_with_category(conn, "ignored_category"):
        if category is not None:
            counts[category] = counts.get(category, 0) + 1
    music = conn.execute("SELECT COUNT(*) FROM staging_raw WHERE auto_reason = 'music_category' "
                         "AND processing_status = 'processed'").fetchone()[0]
    return {"music_videos": music, "categories": sorted(
        ({"category": c, "name": CATEGORY_NAMES.get(c, f"Category {c}"), "videos": n,
          "auto": c in auto_ignored_categories(conn)} for c, n in counts.items()),
        key=lambda x: -x["videos"])}


def imported_by_category(conn: sqlite3.Connection) -> list[dict]:
    """Channels whose videos were imported because YouTube files them under Music."""
    rows = conn.execute(
        """SELECT json_extract(payload_json, '$.subtitles[0].name') AS channel, COUNT(*) AS videos,
                  MAX(json_extract(payload_json, '$.title')) AS example
           FROM staging_raw WHERE auto_reason = 'music_category' AND processing_status = 'processed'
           GROUP BY channel ORDER BY videos DESC, channel""").fetchall()
    return [dict(r) for r in rows]


def unimport(conn: sqlite3.Connection, staging_ids: list[str], status: str) -> int:
    """Take plays back out (their staging rows get `status`); tracks left with nothing are removed."""
    tracks = set()
    for sid in staging_ids:
        row = conn.execute("SELECT play_id FROM staging_raw WHERE staging_id = ?", (sid,)).fetchone()
        if row and row["play_id"]:
            pid = row["play_id"]
            t = conn.execute("SELECT track_id FROM plays WHERE play_id = ?", (pid,)).fetchone()
            if t:
                tracks.add(t[0])
            conn.execute("UPDATE staging_raw SET play_id = NULL WHERE play_id = ?", (pid,))
            conn.execute("DELETE FROM plays WHERE play_id = ?", (pid,))
        conn.execute("UPDATE staging_raw SET processing_status = ?, auto_reason = NULL WHERE staging_id = ?",
                     (status, sid))
    for tid in tracks:   # only tracks nothing else points to: no play, love, memory or own style
        if conn.execute(
                """SELECT EXISTS(SELECT 1 FROM plays WHERE track_id = :t) OR EXISTS(SELECT 1 FROM track_love WHERE track_id = :t)
                       OR EXISTS(SELECT 1 FROM track_memories WHERE track_id = :t) OR EXISTS(SELECT 1 FROM track_styles WHERE track_id = :t)
                       OR EXISTS(SELECT 1 FROM playlist_tracks WHERE track_id = :t)""",
                {"t": tid}).fetchone()[0]:
            continue
        conn.execute("UPDATE staging_raw SET candidate_track_id = NULL WHERE candidate_track_id = ?", (tid,))
        for table in ("track_aliases", "track_tags", "track_style_check", "track_style_suggestions", "love_proposals",
                      "track_artists"):
            conn.execute(f"DELETE FROM {table} WHERE track_id = ?", (tid,))
        conn.execute("DELETE FROM tracks WHERE track_id = ?", (tid,))
    conn.commit()
    return len(staging_ids)


def remove_imported_channel(conn: sqlite3.Connection, channel: str) -> int:
    """'Not music' for a channel imported by its YouTube category: its plays are taken out and
    the channel is ignored from now on (Ignored channels can undo it)."""
    ids = [r[0] for r in conn.execute(
        """SELECT staging_id FROM staging_raw WHERE auto_reason = 'music_category' AND processing_status = 'processed'
             AND json_extract(payload_json, '$.subtitles[0].name') = ?""", (channel,))]
    _save_list(conn, "youtube_channel_blocklist", channel_blocklist(conn) | {channel})
    n = unimport(conn, ids, "ignored_channel")
    proposals.refresh(conn)
    return n


def undo_ignored_category(conn: sqlite3.Connection, category: int) -> int:
    """Stop setting a category aside: its videos go back to Review, and new ones too."""
    db.set_setting(conn, AUTO_IGNORE_SETTING, json.dumps(sorted(auto_ignored_categories(conn) - {category})))
    ids = [row["staging_id"] for row, _, c in _candidates_with_category(conn, "ignored_category") if c == category]
    conn.executemany("UPDATE staging_raw SET processing_status = 'non_music_candidate' WHERE staging_id = ?",
                     [(i,) for i in ids])
    conn.commit()
    return len(ids)


def ignored_channels(conn: sqlite3.Connection) -> list[dict]:
    """Channels marked "Not music", with how many of your videos they hold."""
    counts = {r[0]: (r[1], r[2]) for r in conn.execute(
        """SELECT json_extract(payload_json, '$.subtitles[0].name'), COUNT(*), MAX(json_extract(payload_json, '$.time'))
           FROM staging_raw WHERE processing_status = 'ignored_channel' GROUP BY 1""")}
    out = [{"channel": ch, "videos": counts.get(ch, (0, None))[0], "last": counts.get(ch, (0, None))[1]}
           for ch in channel_blocklist(conn)]
    return sorted(out, key=lambda c: (-c["videos"], c["channel"].lower()))


def undo_ignored_channel(conn: sqlite3.Connection, channel: str) -> int:
    """Forget "Not music" for a channel: its videos go back to Review. Returns how many."""
    _save_list(conn, "youtube_channel_blocklist", channel_blocklist(conn) - {channel})
    n = conn.execute("""UPDATE staging_raw SET processing_status = 'non_music_candidate'
                        WHERE processing_status = 'ignored_channel'
                          AND json_extract(payload_json, '$.subtitles[0].name') = ?""", (channel,)).rowcount
    conn.commit()
    return n


def decide_channel(conn: sqlite3.Connection, channel: str | None, is_music: bool) -> int:
    """Approve (whitelist + import its plays) or ignore every pending video of a channel."""
    where = ("processing_status = 'non_music_candidate' AND "
             + ("json_extract(payload_json, '$.subtitles[0].name') IS NULL" if channel is None
                else "json_extract(payload_json, '$.subtitles[0].name') = ?"))
    params = () if channel is None else (channel,)
    rows = conn.execute(f"SELECT staging_id, source_type, payload_json FROM staging_raw WHERE {where}",
                        params).fetchall()
    if not is_music:
        conn.execute(f"UPDATE staging_raw SET processing_status = 'ignored_channel' WHERE {where}", params)
        if channel:   # remembered: its next videos are ignored too
            _save_list(conn, "youtube_channel_blocklist", channel_blocklist(conn) | {channel})
        conn.commit()
        return len(rows)
    if channel:
        _save_list(conn, "youtube_channel_whitelist", channel_whitelist(conn) | {channel})
        _save_list(conn, "youtube_channel_blocklist", channel_blocklist(conn) - {channel})
    matcher = Matcher(conn)
    r = ImportReport("youtube_takeout")
    for row in rows:
        rec = _reparse(row["source_type"], json.loads(row["payload_json"]))
        if rec:
            process_play(conn, matcher, rec, row["staging_id"], r, set(), force_music=True)
    conn.commit()
    proposals.refresh(conn)
    return len(rows)
