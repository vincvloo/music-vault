"""Artist styles and countries from MusicBrainz (free, no key).

MusicBrainz rules: at most 1 request per second, and a User-Agent naming the application.
One artist search returns the artist's tags, country and aliases, so one request per artist is
usually enough. When several artists share the exact name (there are many "Ren"), one more
request searches a recording of yours to pick the right one.

Artists are looked up most important first (loved songs, then plays). Each result is stored in
artist_info / artist_tags, so a run can stop at any time and the next one continues.
Only artist names and song titles are sent; never memories or listening data.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from . import db, styles
from .normalize import artist_slug, strip_accents

API = "https://musicbrainz.org/ws/2"
USER_AGENT = "MusicVault/0.1 ( https://github.com/vincvloo/music-vault )"
MIN_INTERVAL = 1.1          # seconds between requests (limit is 1/s)
RETRIES = 30                # MusicBrainz often answers "busy, retry in 1 s" when overloaded
APPLY_EVERY = 25            # refresh track styles while the run goes on
SEPARATORS = (" & ", " x ", " X ", ", ", " / ", " and ", " et ")


def _fold(s: str) -> str:
    return " ".join(strip_accents(s).casefold().replace("’", "'").split())


class MusicBrainz:
    def __init__(self, client: httpx.Client | None = None, sleep: Callable[[float], None] = time.sleep):
        self.client = client or httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT})
        self.sleep = sleep
        self._last = 0.0
        self.busy = 0           # how many "busy" answers, shown in the app

    def get(self, path: str, params: dict) -> dict:
        for attempt in range(RETRIES):
            wait = self._last + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                self.sleep(wait)
            self._last = time.monotonic()
            resp = self.client.get(f"{API}/{path}", params={**params, "fmt": "json"})
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (429, 503) or resp.status_code >= 500:
                # Busy: wait as long as asked (min 1 s), a little longer after many refusals in a row.
                self.busy += 1
                self.sleep(max(float(resp.headers.get("retry-after") or 1), 1.0) + min(attempt, 10) * 0.3)
                continue
            resp.raise_for_status()
        raise httpx.HTTPError(f"MusicBrainz still busy after {RETRIES} tries")

    @staticmethod
    def _q(text: str) -> str:
        return '"' + text.replace("\\", " ").replace('"', " ") + '"'

    def search_artist(self, name: str) -> list[dict]:
        return self.get("artist", {"query": f"artist:{self._q(name)}", "limit": 10}).get("artists", [])

    def search_recordings(self, artist: str, title: str) -> list[dict]:
        return self.get("recording", {"query": f"recording:{self._q(title)} AND artist:{self._q(artist)}",
                                      "limit": 15}).get("recordings", [])

    def recording_artist_ids(self, artist: str, title: str) -> set[str]:
        data = self.get("recording", {"query": f"recording:{self._q(title)} AND artist:{self._q(artist)}",
                                      "limit": 10})
        return {c["artist"]["id"] for r in data.get("recordings", [])
                for c in r.get("artist-credit", []) if isinstance(c, dict) and "artist" in c}


@dataclass
class Lookup:
    status: str                       # found | not_found | ambiguous
    artist: dict | None = None
    queried: str = ""


def _same_name(candidate: dict, name: str) -> bool:
    target = _fold(name)
    names = [candidate.get("name", ""), candidate.get("sort-name", "")]
    names += [a.get("name", "") for a in candidate.get("aliases") or []]
    return any(_fold(n) == target for n in names if n)


def find_artist(mb: MusicBrainz, name: str, track_title: str | None) -> Lookup:
    """Exact-name match; ties broken with one of your recordings; "A & B" falls back to A."""
    queries = [name] + [name.split(sep, 1)[0] for sep in SEPARATORS if sep in name]
    for q in dict.fromkeys(x.strip() for x in queries if x.strip()):
        same = [a for a in mb.search_artist(q) if _same_name(a, q)]
        if len(same) == 1:
            return Lookup("found", same[0], q)
        if len(same) > 1:
            if track_title:
                ids = mb.recording_artist_ids(q, track_title)
                picked = [a for a in same if a["id"] in ids]
                if len(picked) == 1:
                    return Lookup("found", picked[0], q)
            # Still unsure: take a clear favourite (far more tagged), else give up.
            ranked = sorted(same, key=lambda a: -sum(t.get("count", 0) for t in a.get("tags") or []))
            top = sum(t.get("count", 0) for t in ranked[0].get("tags") or [])
            second = sum(t.get("count", 0) for t in ranked[1].get("tags") or [])
            if top >= 5 and top >= 3 * max(second, 1):
                return Lookup("found", ranked[0], q)
            return Lookup("ambiguous", None, q)
    return Lookup("not_found")


def artists_to_look_up(conn, retry_not_found: bool = False) -> list[tuple[str, str, str | None]]:
    """[(artist_key, display name, most played title)], most important first, skipping done ones."""
    done_status = ("found", "ambiguous") if retry_not_found else ("found", "ambiguous", "not_found")
    q = ",".join("?" * len(done_status))
    done = {r[0] for r in conn.execute(f"SELECT artist_key FROM artist_info WHERE status IN ({q})", done_status)}
    rows = conn.execute(
        """SELECT t.artist, t.title, COALESCE(l.is_loved, 0) AS loved,
                  (SELECT COUNT(*) FROM plays p WHERE p.track_id = t.track_id) AS plays
           FROM tracks t LEFT JOIN track_love l USING (track_id)""").fetchall()
    score: Counter = Counter()
    names: dict[str, Counter] = {}
    best: dict[str, tuple[int, str]] = {}
    for r in rows:
        key = artist_slug(r["artist"])
        if not key or key in done:
            continue
        score[key] += r["plays"] + 20 * r["loved"]
        names.setdefault(key, Counter())[r["artist"]] += r["plays"] + 1
        if r["plays"] >= best.get(key, (-1, ""))[0]:
            best[key] = (r["plays"], r["title"])
    return [(k, names[k].most_common(1)[0][0], best[k][1]) for k, _ in score.most_common()]


def save(conn, key: str, name: str, found: Lookup) -> None:
    a = found.artist or {}
    conn.execute(
        """INSERT OR REPLACE INTO artist_info(artist_key, name, status, mbid, mb_name, country, area, mb_type,
             disambiguation, fetched_at_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (key, name, found.status, a.get("id"), a.get("name"), a.get("country"),
         (a.get("area") or {}).get("name"), a.get("type"), a.get("disambiguation"), db.utc_now()))
    conn.execute("DELETE FROM artist_tags WHERE artist_key = ? AND source = 'musicbrainz'", (key,))
    conn.executemany("INSERT OR IGNORE INTO artist_tags(artist_key, source, tag, weight) VALUES (?, 'musicbrainz', ?, ?)",
                     [(key, t["name"], t.get("count", 1)) for t in a.get("tags") or [] if t.get("count", 0) > 0])


@dataclass
class Progress:
    running: bool = False
    total: int = 0
    done: int = 0
    found: int = 0
    not_found: int = 0
    ambiguous: int = 0
    errors: int = 0
    busy: int = 0
    phase: str = "artists"      # artists | songs
    songs_total: int = 0
    songs_done: int = 0
    songs_found: int = 0
    suggested: int = 0
    years: int = 0              # release years filled in
    phase_started_at: float | None = None
    current: str | None = None
    started_at: float | None = None
    last_error: str | None = None
    songs_estimate: int = 0     # songs still to check, known before their phase starts
    stop: threading.Event = field(default_factory=threading.Event, repr=False)

    def as_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "stop"}
        done, total = (self.songs_done, self.songs_total) if self.phase == "songs" else (self.done, self.total)
        start = self.phase_started_at or self.started_at
        # Measured speed once a few are done (MusicBrainz slows down when busy); songs come after artists.
        per = ((time.time() - start) / done) if done >= 5 and start else MIN_INTERVAL
        left = total - done + (self.songs_estimate if self.phase == "artists" else 0)
        d["eta_minutes"] = round(left * per / 60) if self.running else None
        return d


def run(conn, progress: Progress | None = None, mb: MusicBrainz | None = None, limit: int | None = None,
        retry_not_found: bool = False, songs: bool = True,
        on_step: Callable[[Progress], None] | None = None) -> Progress:
    """Artists first (styles and country), then important songs (styles that differ, as proposals)."""
    p = progress or Progress()
    mb = mb or MusicBrainz()
    todo = artists_to_look_up(conn, retry_not_found)[:limit]
    p.total, p.done, p.running = len(todo), 0, True
    p.started_at = p.phase_started_at = time.time()
    p.songs_estimate = len(songs_to_check(conn)) if songs else 0
    try:
        for key, name, title in todo:
            if p.stop.is_set():
                break
            p.current = name
            try:
                found = find_artist(mb, name, title)
            except httpx.HTTPError as e:
                p.errors += 1
                p.last_error = f"{name}: {e}"
                conn.execute("INSERT OR REPLACE INTO artist_info(artist_key, name, status, fetched_at_utc) "
                             "VALUES (?, ?, 'error', ?)", (key, name, db.utc_now()))
            else:
                save(conn, key, name, found)
                setattr(p, found.status, getattr(p, found.status) + 1)
            p.done += 1
            p.busy = mb.busy
            conn.commit()
            if p.done % APPLY_EVERY == 0:
                styles.apply(conn)
            if on_step:
                on_step(p)
        styles.apply(conn)
        if songs and not p.stop.is_set():
            _run_songs(conn, p, mb, limit, on_step)
    finally:
        styles.apply(conn)
        p.running, p.current = False, None
    return p


# ---------------------------------------------------------------- songs
SONG_MIN_PLAYS = 5      # songs worth checking one by one: loved, or played at least this often
SONG_MIN_VOTES = 2      # a song tag needs this many MusicBrainz votes (single votes are often wrong)


def songs_to_check(conn) -> list[tuple[str, str, str]]:
    """[(track_id, artist, title)]: loved or often played, not checked yet, without styles you set. Loved first."""
    rows = conn.execute(
        """SELECT t.track_id, t.artist, t.title, COALESCE(l.is_loved, 0) AS loved,
                  (SELECT COUNT(*) FROM plays p WHERE p.track_id = t.track_id) AS plays
           FROM tracks t LEFT JOIN track_love l USING (track_id)
           WHERE NOT EXISTS (SELECT 1 FROM track_style_check c WHERE c.track_id = t.track_id AND c.status <> 'error')
             AND NOT EXISTS (SELECT 1 FROM track_styles s WHERE s.track_id = t.track_id)""").fetchall()
    keep = [r for r in rows if r["loved"] or r["plays"] >= SONG_MIN_PLAYS]
    keep.sort(key=lambda r: (-r["loved"], -r["plays"]))
    return [(r["track_id"], r["artist"], r["title"]) for r in keep]


def _bare(text: str) -> str:
    return re.sub(r"[^\w]+", "", _fold(text))


def song_tags(mb: MusicBrainz, artist: str, title: str, artist_mbid: str | None) -> tuple[str, str | None, list, int | None]:
    """(status, recording id, [[tag, votes]], release year) for one song: every recording with the same
    title by the same artist, each tag with its best vote count, and the earliest release year."""
    recs = []
    for r in mb.search_recordings(artist, title):
        if _bare(r.get("title", "")) != _bare(title):
            continue
        credits = [c for c in r.get("artist-credit", []) if isinstance(c, dict)]
        if artist_mbid:
            ok = any((c.get("artist") or {}).get("id") == artist_mbid for c in credits)
        else:
            ok = any(_bare(c.get("name") or (c.get("artist") or {}).get("name", "")) == _bare(artist) for c in credits)
        if ok:
            recs.append(r)
    if not recs:
        return "not_found", None, [], None
    votes: dict[str, list] = {}
    for r in recs:
        for t in r.get("tags") or []:
            k = styles.style_key(t["name"])
            if t.get("count", 0) > votes.get(k, ["", 0])[1]:
                votes[k] = [t["name"], t.get("count", 0)]
    years = [int(d[:4]) for r in recs if re.match(r"\d{4}", d := r.get("first-release-date") or "")]
    year = min((y for y in years if 1900 <= y <= 2100), default=None)
    return "found", recs[0].get("id"), sorted(votes.values(), key=lambda tv: -tv[1]), year


def suggest(conn, track_id: str, artist: str, tags: list, genres: styles.Genres | None = None) -> list[str] | None:
    """Propose the song's own styles when they bring a genre its artist doesn't have. Returns them, or None."""
    song = styles.pick_styles([(t, v) for t, v in tags if v >= SONG_MIN_VOTES], "musicbrainz")
    if not song:
        return None
    g = genres or styles.Genres(conn)
    artist_styles, _ = styles.artist_styles(conn, artist_slug(artist))
    if not set(g.summarize(song)) - set(g.summarize(artist_styles)):
        return None
    if conn.execute("SELECT 1 FROM track_style_suggestions WHERE track_id = ? AND status <> 'pending'",
                    (track_id,)).fetchone():
        return None     # you already decided
    conn.execute("INSERT OR REPLACE INTO track_style_suggestions(track_id, styles_json, status, created_at_utc) "
                 "VALUES (?, ?, 'pending', ?)", (track_id, json.dumps(song, ensure_ascii=False), db.utc_now()))
    return song


def _run_songs(conn, p: Progress, mb: MusicBrainz, limit: int | None, on_step) -> None:
    todo = songs_to_check(conn)[:limit]
    p.phase, p.songs_total, p.songs_done, p.phase_started_at, p.songs_estimate = "songs", len(todo), 0, time.time(), 0
    mbids = {k: (m, n) for k, m, n in conn.execute(
        "SELECT artist_key, mbid, mb_name FROM artist_info WHERE status = 'found'")}
    genres = styles.Genres(conn)
    for track_id, artist, title in todo:
        if p.stop.is_set():
            break
        p.current = f"{artist} – {title}"
        mbid, mb_name = mbids.get(artist_slug(artist), (None, None))
        try:
            status, rec_id, tags, year = song_tags(mb, mb_name or artist, title, mbid)
        except httpx.HTTPError as e:
            p.errors += 1
            p.last_error = f"{artist} – {title}: {e}"
            status, rec_id, tags, year = "error", None, [], None
        if year:   # earliest release: fills unknown years and replaces YouTube's (maybe a reissue)
            p.years += conn.execute(
                "UPDATE tracks SET release_year = ?, release_year_source = 'musicbrainz' WHERE track_id = ? "
                "AND (release_year IS NULL OR release_year_source = 'youtube')", (year, track_id)).rowcount
        conn.execute("INSERT OR REPLACE INTO track_style_check(track_id, status, mbid, tags_json, fetched_at_utc) "
                     "VALUES (?, ?, ?, ?, ?)", (track_id, status, rec_id, json.dumps(tags, ensure_ascii=False), db.utc_now()))
        if status == "found":
            p.songs_found += 1
            if suggest(conn, track_id, artist, tags, genres):
                p.suggested += 1
        p.songs_done += 1
        p.busy = mb.busy
        conn.commit()
        if on_step:
            on_step(p)


def decide(conn, track_id: str, accept: bool) -> None:
    """Accept (the song gets these styles) or ignore a proposal."""
    row = conn.execute("SELECT styles_json FROM track_style_suggestions WHERE track_id = ?", (track_id,)).fetchone()
    if row is None:
        raise KeyError(track_id)
    if accept:
        styles.set_track_styles(conn, track_id, json.loads(row[0]))
        styles.apply(conn, track_id=track_id)
    conn.execute("UPDATE track_style_suggestions SET status = ?, decided_at_utc = ? WHERE track_id = ?",
                 ("accepted" if accept else "dismissed", db.utc_now(), track_id))
    conn.commit()


def pending_suggestions(conn) -> list[dict]:
    """Proposals waiting for you, most played first, with the artist's styles to compare."""
    g = styles.Genres(conn)
    rows = conn.execute(
        """SELECT s.track_id, s.styles_json, t.artist, t.title, t.youtube_video_id, t.spotify_uri, t.search_fallback,
                  COALESCE(l.is_loved, 0) AS loved,
                  (SELECT COUNT(*) FROM plays p WHERE p.track_id = t.track_id) AS plays
           FROM track_style_suggestions s JOIN tracks t USING (track_id) LEFT JOIN track_love l USING (track_id)
           WHERE s.status = 'pending' ORDER BY loved DESC, plays DESC""").fetchall()
    out = []
    for r in rows:
        song = json.loads(r["styles_json"])
        artist, _ = styles.artist_styles(conn, artist_slug(r["artist"]))
        out.append({**{k: r[k] for k in ("track_id", "artist", "title", "youtube_video_id", "spotify_uri",
                                          "search_fallback", "loved", "plays")},
                    "styles": [{"style": x, "genre": g.of(x)} for x in song],
                    "artist_styles": [{"style": x, "genre": g.of(x)} for x in artist]})
    return out


# ---------------------------------------------------------------- background job (web app)
_job = Progress()
_lock = threading.Lock()


def job_status() -> dict:
    return _job.as_dict()


def start_job() -> bool:
    """Start looking up artists in a background thread. False if already running."""
    global _job
    with _lock:
        if _job.running:
            return False
        _job = Progress(running=True)
        job = _job

    def work():
        conn = db.connect()
        try:
            run(conn, job)
        except Exception as e:  # noqa: BLE001 - keep the server alive; show what went wrong
            job.last_error = f"{e.__class__.__name__}: {e}"
        finally:
            job.running = False
            conn.close()

    threading.Thread(target=work, name="musicbrainz", daemon=True).start()
    return True


def stop_job() -> None:
    _job.stop.set()


def summary(conn) -> dict:
    counts = dict(conn.execute("SELECT status, COUNT(*) FROM artist_info GROUP BY status").fetchall())
    styled = conn.execute("SELECT style_source, COUNT(*) FROM tracks GROUP BY style_source").fetchall()
    songs = dict(conn.execute("SELECT status, COUNT(*) FROM track_style_check GROUP BY status").fetchall())
    pending = conn.execute("SELECT COUNT(*) FROM track_style_suggestions WHERE status = 'pending'").fetchone()[0]
    return {"artists_left": len(artists_to_look_up(conn)), "artists": counts, "tracks_by_source": dict(styled),
            "songs_left": len(songs_to_check(conn)), "songs": songs, "suggestions_pending": pending}
