"""FastAPI app: JSON API under /api, built frontend everywhere else."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.parse
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from .. import (
    backup,
    db,
    enrich,
    google_sync,
    jobs,
    listenbrainz_sync,
    listening,
    looking_back,
    memory_graph,
    metrics,
    pipeline,
    proposals,
    styles,
)
from ..normalize import artist_slug
from . import auth


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Background jobs that run while the vault runs: the daily backup, the lookups that carry on
    by themselves, the daily Google (YouTube) sync and the hourly ListenBrainz (Spotify) sync."""
    stop = threading.Event()
    if os.environ.get("VAULT_NO_SCHEDULER") != "1":
        threading.Thread(target=backup.scheduler, args=(stop,), name="backups", daemon=True).start()
        threading.Thread(target=jobs.scheduler, args=(stop,), name="jobs", daemon=True).start()
        threading.Thread(target=google_sync.scheduler, args=(stop,), name="scheduler", daemon=True).start()
        threading.Thread(target=listenbrainz_sync.scheduler, args=(stop,), name="lb-scheduler", daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="Music Vault", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
FRONTEND_DIST = Path(os.environ.get("VAULT_WEB", db.PROJECT_ROOT / "frontend" / "dist"))
_failed_logins: dict[str, list[float]] = {}


def get_conn() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


Conn = Depends(get_conn)


LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_own: tuple[float, set[str]] = (float("-inf"), set())   # never read yet


def own_addresses() -> set[str]:
    """The PC's loopback and network addresses. Opening the app at http://<pc-ip>:8765 from
    the PC itself arrives from that address. Re-read every minute: the Wi-Fi address changes."""
    global _own
    now = time.monotonic()
    if now - _own[0] > 60:
        found = set(LOOPBACK)
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None):
                found.add(str(info[4][0]).split("%")[0])
        except OSError:
            pass
        _own = (now, found)
    return _own[1]


def is_local(request: Request) -> bool:
    """True when the request comes from the PC itself, through localhost or the PC's own
    network address. The PIN only guards other devices on the Wi-Fi: someone at the PC
    already has the database file. A request forwarded by a proxy (the Vite dev server)
    counts as local only if the original client was local too."""
    mine = own_addresses()
    if not request.client or request.client.host.removeprefix("::ffff:") not in mine:
        return False
    # A web page elsewhere can point its own domain at this PC (DNS rebinding): it isn't you.
    host = (request.url.hostname or "").strip("[]").lower()
    if "." in host and host not in mine:
        return False
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return all(ip.strip().removeprefix("::ffff:") in mine for ip in forwarded.split(","))
    return True


def client_ip(request: Request) -> str:
    """Who is signing in. Behind a proxy on this PC (Tailscale), the device it speaks for."""
    ip = request.client.host.removeprefix("::ffff:") if request.client else "?"
    forwarded = request.headers.get("x-forwarded-for")
    return forwarded.split(",")[-1].strip() if forwarded and ip in own_addresses() else ip


@app.middleware("http")
async def require_pin(request: Request, call_next):
    path = request.url.path
    # Another website open in your browser must not be able to press the vault's buttons.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"detail": "Not from another website"}, status_code=403)
    if path.startswith("/api/") and not path.startswith("/api/auth/") and not is_local(request):
        conn = db.connect()
        try:
            ok = auth.valid_token(conn, request.cookies.get(auth.COOKIE))
        finally:
            conn.close()
        if not ok:
            return JSONResponse({"detail": "PIN required"}, status_code=401)
    return await call_next(request)


# ------------------------------------------------------------------ auth
class PinIn(BaseModel):
    pin: str


@app.get("/api/auth/status")
def auth_status(request: Request, conn: sqlite3.Connection = Conn):
    local = is_local(request)
    return {"authenticated": local or auth.valid_token(conn, request.cookies.get(auth.COOKIE)),
            "local": local,
            "dev": os.environ.get("VAULT_DEV") == "1",
            "pin_set": bool(db.get_setting(conn, "pin_hash"))}


@app.post("/api/auth/login")
def login(body: PinIn, request: Request, response: Response, conn: sqlite3.Connection = Conn):
    ip = client_ip(request)
    recent = [t for t in _failed_logins.get(ip, []) if time.time() - t < 300]
    if len(recent) >= 5:
        raise HTTPException(429, "Too many attempts, wait 5 minutes")
    stored = db.get_setting(conn, "pin_hash")
    if not stored:
        raise HTTPException(403, "No PIN yet: choose one on the PC, in Settings → Phone")
    if not auth.check_pin(body.pin, stored):
        _failed_logins[ip] = [*recent, time.time()]
        raise HTTPException(401, "Wrong PIN")
    _failed_logins.pop(ip, None)
    response.set_cookie(auth.COOKIE, auth.make_token(conn), max_age=auth.MAX_AGE,
                        httponly=True, samesite="lax")
    return {"ok": True}


def _pc_only(request: Request) -> None:
    if not is_local(request):
        raise HTTPException(403, "Do this on the PC itself")


@app.put("/api/auth/pin")
def put_pin(body: PinIn, request: Request, conn: sqlite3.Connection = Conn):
    """Choose or change the PIN, from the PC only. Devices signed in with the old one must sign in again."""
    _pc_only(request)
    if not re.fullmatch(r"[0-9]{6,12}", body.pin):
        raise HTTPException(400, "Use 6 to 12 digits")
    db.set_setting(conn, "pin_hash", auth.hash_pin(body.pin))
    return {"ok": True}


@app.get("/api/phone")
def get_phone(request: Request, conn: sqlite3.Connection = Conn):
    _pc_only(request)
    from .. import phone
    port = (request.scope.get("server") or (None, 8765))[1] or 8765
    return phone.status(port, bool(db.get_setting(conn, "pin_hash")))


class DesktopIn(BaseModel):
    start_with_windows: bool


@app.get("/api/desktop")
def get_desktop(request: Request):
    from .. import desktop
    here = desktop.installed_app() and is_local(request)
    return {"app": here, "start_with_windows": here and desktop.starts_with_windows()}


@app.get("/api/update")
def get_update(request: Request):
    from .. import desktop, update
    if not (desktop.installed_app() and is_local(request)):
        return {"can_update": False}
    return update.status()


@app.post("/api/update")
def start_update(request: Request):
    _pc_only(request)
    from .. import desktop, update
    if not desktop.installed_app():
        raise HTTPException(400, "Only the installed app can update itself")
    try:
        update.start()
    except OSError as e:
        raise HTTPException(500, str(e)) from e
    return update.status()


@app.put("/api/desktop")
def put_desktop(body: DesktopIn, request: Request):
    _pc_only(request)
    from .. import desktop
    if not desktop.installed_app():
        raise HTTPException(400, "Only the installed app can start with Windows")
    try:
        desktop.set_start_with_windows(body.start_with_windows)
    except (OSError, subprocess.SubprocessError) as e:
        raise HTTPException(500, f"Windows refused: {e}") from e
    return get_desktop(request)


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


# ------------------------------------------------------------------ dashboard
def _filters(scope: str, start: str | None, end: str | None, platform: str | None,
             account: str | None = None) -> metrics.Filters:
    return metrics.Filters(scope=scope, start=start or None, end=end or None,
                           platforms=tuple(p for p in (platform or "").split(",") if p),
                           accounts=tuple(a for a in (account or "").split(",") if a))


@app.get("/api/board")
def get_board(conn: sqlite3.Connection = Conn):
    from .. import board
    return board.board(conn)


@app.get("/api/playlists")
def get_playlists(conn: sqlite3.Connection = Conn):
    from .. import playlists
    return playlists.overview(conn)


@app.get("/api/playlists/{kind}")
def get_playlist(kind: str, type: str | None = None, sub: str | None = None, decade: int | None = None,
                 country: str | None = None, language: str | None = None, sort: str | None = None,
                 track_id: str | None = None, artist: str | None = None, limit: int = 100,
                 conn: sqlite3.Connection = Conn):
    from .. import playlists
    f = playlists.Filters(type, sub, decade, country, language)
    try:
        return playlists.playlist(conn, kind, f, sort, track_id, artist, min(max(limit, 1), 500))
    except ValueError:
        raise HTTPException(404, f"No playlist called {kind}") from None


@app.get("/api/evolution")
def get_evolution(same_months: bool = True, conn: sqlite3.Connection = Conn):
    from .. import board
    return board.evolution(conn, same_months)


@app.get("/api/dashboard")
def dashboard(scope: str = "all", start: str | None = None, end: str | None = None,
              platform: str | None = None, account: str | None = None, conn: sqlite3.Connection = Conn):
    return metrics.dashboard(conn, _filters(scope, start, end, platform, account))


# ------------------------------------------------------------------ accounts
@app.get("/api/accounts")
def list_accounts(conn: sqlite3.Connection = Conn):
    rows = conn.execute(
        """SELECT account, COUNT(*) AS plays, MIN(played_at_utc) AS first, MAX(played_at_utc) AS last,
                  GROUP_CONCAT(DISTINCT platform) AS platforms
           FROM plays WHERE account IS NOT NULL GROUP BY account ORDER BY plays DESC""").fetchall()
    return [{**dict(r), "platforms": (r["platforms"] or "").split(",")} for r in rows]


class AccountRename(BaseModel):
    name: str
    new_name: str


@app.put("/api/accounts")
def rename_account(body: AccountRename, conn: sqlite3.Connection = Conn):
    """Rename an account label. Renaming to an existing label merges the two."""
    new = pipeline.clean_account(body.new_name)
    conn.execute("UPDATE plays SET account = ? WHERE account = ?", (new, body.name))
    conn.execute("UPDATE sync_runs SET account = ? WHERE account = ?", (new, body.name))
    if (db.get_setting(conn, google_sync.K_ACCOUNT) or pipeline.DEFAULT_ACCOUNT) == body.name:
        db.set_setting(conn, google_sync.K_ACCOUNT, new)   # the daily sync follows the rename
    if db.get_setting(conn, listenbrainz_sync.K_ACCOUNT) == body.name:
        db.set_setting(conn, listenbrainz_sync.K_ACCOUNT, new)
    conn.commit()
    return list_accounts(conn)


# ------------------------------------------------------------------ tracks
TRACK_COLS = """t.track_id, t.artist, t.title, t.album, t.release_year, t.spotify_uri,
    t.youtube_video_id, t.search_fallback, t.primary_style, t.secondary_styles_json, t.genres_json, t.style_source,
    t.country, COALESCE(l.is_loved, 0) AS loved,
    (SELECT json_group_array(ta.artist) FROM track_artists ta WHERE ta.track_id = t.track_id) AS featured_json"""


@app.get("/api/tracks")
def list_tracks(q: str = "", loved: bool = False, sort: str = "plays", limit: int = 50,
                offset: int = 0, tag: str = "", genre: str = "", style: str = "", country: str = "",
                conn: sqlite3.Connection = Conn):
    where, params = ["1=1"], []
    if genre == "unclassified":   # tracks without any style yet
        where.append("t.primary_style IS NULL")
    elif genre:                   # any of the song's genres
        where.append("EXISTS (SELECT 1 FROM json_each(t.genres_json) WHERE value = ?)")
        params.append(genre)
    if style:
        where.append("EXISTS (SELECT 1 FROM json_each(t.secondary_styles_json) WHERE lower(value) = lower(?))")
        params.append(style)
    if country:
        where.append("t.country = ?")
        params.append(country)
    if ":" in tag:   # "language:French", "playlist:Chill", ...
        kind, value = tag.split(":", 1)
        where.append("EXISTS (SELECT 1 FROM track_tags g WHERE g.track_id = t.track_id AND g.kind = ? AND g.value = ?)")
        params += [kind, value]
    if q:
        where.append("(t.artist LIKE ? OR t.title LIKE ? OR t.track_id IN "
                     "(SELECT track_id FROM track_artists WHERE artist LIKE ?))")
        params += [f"%{q}%", f"%{q}%", f"%{q}%"]
    if loved:
        where.append("l.is_loved = 1")
    order = {"plays": "plays DESC", "recent": "last_played DESC", "title": "t.artist, t.title"}.get(sort, "plays DESC")
    rows = conn.execute(
        f"""SELECT {TRACK_COLS},
                   (SELECT COUNT(*) FROM plays p WHERE p.track_id = t.track_id AND (p.is_complete = 1 OR p.is_complete IS NULL)) AS plays,
                   (SELECT MAX(played_at_utc) FROM plays p WHERE p.track_id = t.track_id) AS last_played,
                   (SELECT COUNT(*) FROM track_memories tm WHERE tm.track_id = t.track_id) AS memories
            FROM tracks t LEFT JOIN track_love l USING (track_id)
            WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ? OFFSET ?""",
        (*params, min(limit, 200), offset)).fetchall()
    return [dict(r) for r in rows]


def _track_or_404(conn, track_id: str) -> dict:
    row = conn.execute(f"SELECT {TRACK_COLS} FROM tracks t LEFT JOIN track_love l USING (track_id) "
                       "WHERE t.track_id = ?", (track_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Track not found")
    return dict(row)


@app.get("/api/tracks/{track_id}")
def get_track(track_id: str, conn: sqlite3.Connection = Conn):
    t = _track_or_404(conn, track_id)
    love = conn.execute("SELECT * FROM track_love WHERE track_id = ?", (track_id,)).fetchone()
    prop = conn.execute("SELECT * FROM love_proposals WHERE track_id = ?", (track_id,)).fetchone()
    plays = conn.execute(
        """SELECT COUNT(*) AS n, MIN(played_at_utc) AS first, MAX(played_at_utc) AS last
           FROM plays p WHERE track_id = ? AND (p.is_complete = 1 OR p.is_complete IS NULL)""", (track_id,)).fetchone()
    by_month = conn.execute(
        """SELECT substr(played_at_utc, 1, 7) AS month, COUNT(*) AS plays FROM plays p
           WHERE track_id = ? AND (p.is_complete = 1 OR p.is_complete IS NULL) GROUP BY month ORDER BY month""", (track_id,)).fetchall()
    by_platform = conn.execute(
        "SELECT platform, COUNT(*) AS plays FROM plays p WHERE track_id = ? AND (p.is_complete = 1 OR p.is_complete IS NULL) GROUP BY platform",
        (track_id,)).fetchall()
    mems = conn.execute(
        """SELECT m.* FROM memories m JOIN track_memories tm USING (memory_id)
           WHERE tm.track_id = ? ORDER BY m.updated_at_utc DESC""", (track_id,)).fetchall()
    tags: dict[str, list[str]] = {}
    for row in conn.execute("SELECT kind, value FROM track_tags WHERE track_id = ? ORDER BY kind, value", (track_id,)):
        tags.setdefault(row["kind"], []).append(row["value"])
    return {**t, "tags": tags, **_styles_of(conn, t), "love": dict(love) if love else None, "proposal": dict(prop) if prop else None,
            "plays": dict(plays), "by_month": [dict(r) for r in by_month],
            "by_platform": [dict(r) for r in by_platform], "memories": [_memory(m) for m in mems]}


def _styles_of(conn, t: dict) -> dict:
    """A song's styles (each with its genre), its genres, and its artist's styles."""
    g = styles.Genres(conn)
    key = artist_slug(t["artist"])
    own = [r[0] for r in conn.execute("SELECT style FROM track_styles WHERE track_id = ? ORDER BY position",
                                      (t["track_id"],))]
    artist, artist_src = styles.artist_styles(conn, key)
    auto, auto_src = styles.artist_styles(conn, key, automatic=True)
    song = json.loads(t.pop("secondary_styles_json") or "[]")
    t.pop("genres_json", None)

    def tagged(names: list[str]) -> list[dict]:
        return [{"style": s, "genre": g.of(s)} for s in names]

    proposal = conn.execute("SELECT styles_json FROM track_style_suggestions WHERE track_id = ? AND status = 'pending'",
                            (t["track_id"],)).fetchone()
    return {"styles": tagged(song), "genres": g.summarize(song), "own_styles": bool(own),
            "style_proposal": tagged(json.loads(proposal[0])) if proposal else None,
            "artist_styles": {"styles": tagged(artist), "source": artist_src,
                              "automatic": tagged(auto), "automatic_source": auto_src}}


@app.get("/api/styles")
def list_styles(conn: sqlite3.Connection = Conn):
    """Genres, every style in use with its genre, and track counts per genre / country."""
    by_genre: dict[str, int] = {}
    for (genres_json,) in conn.execute("SELECT genres_json FROM tracks"):
        for genre in json.loads(genres_json or "[]") or ["unclassified"]:
            by_genre[genre] = by_genre.get(genre, 0) + 1
    catalog = styles.catalog(conn)
    genres = styles.GENRES + sorted({r["genre"] for r in catalog} - set(styles.GENRES))
    countries = conn.execute("SELECT country, COUNT(*) AS tracks FROM tracks WHERE country IS NOT NULL "
                             "GROUP BY country ORDER BY tracks DESC").fetchall()
    return {"genres": genres, "tracks_by_genre": by_genre, "styles": catalog,
            "countries": [dict(r) for r in countries]}


class StylesIn(BaseModel):
    styles: list[str]


@app.put("/api/tracks/{track_id}/styles")
def put_track_styles(track_id: str, body: StylesIn, conn: sqlite3.Connection = Conn):
    """Styles for this song only; an empty list gives it its artist's styles again."""
    _track_or_404(conn, track_id)
    styles.set_track_styles(conn, track_id, body.styles)
    styles.apply(conn, track_id=track_id)
    return get_track(track_id, conn)


class ArtistStylesIn(BaseModel):
    artist: str
    styles: list[str]


@app.put("/api/artists/styles")
def put_artist_styles(body: ArtistStylesIn, conn: sqlite3.Connection = Conn):
    """The artist's styles, for all its songs; an empty list goes back to the sheet / MusicBrainz."""
    styles.set_artist_styles(conn, body.artist, body.styles)
    n = styles.apply(conn, artist_key=artist_slug(body.artist))
    return {"ok": True, "tracks": n}


@app.get("/api/style-suggestions")
def style_suggestions(conn: sqlite3.Connection = Conn):
    """Songs whose MusicBrainz styles bring a genre their artist doesn't have."""
    return enrich.pending_suggestions(conn)


class StyleDecisionIn(BaseModel):
    accept: bool


@app.post("/api/style-suggestions/{track_id}")
def decide_style_suggestion(track_id: str, body: StyleDecisionIn, conn: sqlite3.Connection = Conn):
    try:
        enrich.decide(conn, track_id, body.accept)
    except KeyError:
        raise HTTPException(404, "No proposal for this song") from None
    return {"ok": True}


class GenreIn(BaseModel):
    style: str
    genre: str | None = None


@app.put("/api/styles/genre")
def put_style_genre(body: GenreIn, conn: sqlite3.Connection = Conn):
    """Move a style to another genre (no genre: back to the automatic one), then regroup every song."""
    styles.set_genre(conn, body.style, body.genre)
    styles.apply(conn)
    return list_styles(conn)


@app.get("/api/tags")
def list_tags(conn: sqlite3.Connection = Conn):
    """Every label with how many tracks carry it, for the Tracks filter."""
    rows = conn.execute("SELECT kind, value, COUNT(*) AS tracks FROM track_tags GROUP BY kind, value "
                        "ORDER BY kind, tracks DESC, value").fetchall()
    return [dict(r) for r in rows]


class LoveIn(BaseModel):
    loved: bool


@app.put("/api/tracks/{track_id}/love")
def put_love(track_id: str, body: LoveIn, conn: sqlite3.Connection = Conn):
    _track_or_404(conn, track_id)
    proposals.set_love(conn, track_id, body.loved)
    return {"ok": True}


class TrackPatch(BaseModel):
    release_year: int | None = None
    spotify_uri: str | None = None
    youtube_video_id: str | None = None


@app.patch("/api/tracks/{track_id}")
def patch_track(track_id: str, body: TrackPatch, conn: sqlite3.Connection = Conn):
    _track_or_404(conn, track_id)
    fields = body.model_dump(exclude_unset=True)
    if "release_year" in fields:
        fields["release_year_source"] = "manual" if fields["release_year"] else None
    if fields:
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE tracks SET {sets} WHERE track_id = ?", (*fields.values(), track_id))
        conn.commit()
    return _track_or_404(conn, track_id)


# ------------------------------------------------------------------ proposals
@app.get("/api/proposals")
def get_proposals(conn: sqlite3.Connection = Conn):
    return proposals.pending(conn, 200)


class DecisionIn(BaseModel):
    action: str  # accept | snooze | stats_only


@app.post("/api/proposals/{track_id}")
def decide(track_id: str, body: DecisionIn, conn: sqlite3.Connection = Conn):
    if body.action not in ("accept", "snooze", "stats_only"):
        raise HTTPException(400, "Unknown action")
    proposals.decide(conn, track_id, body.action)
    return {"ok": True}


# ------------------------------------------------------------------ memories
def _memory(row) -> dict:
    d = dict(row)
    d["people"] = json.loads(d.pop("people_json") or "[]")
    return d


class MemoryIn(BaseModel):
    title: str
    kind: str = "other"
    people: list[str] = []
    place: str | None = None
    period_label: str | None = None
    memory_date: str | None = None
    month: str | None = None
    notes: str = ""
    track_ids: list[str] = []


class MemoryPatch(BaseModel):
    title: str | None = None
    kind: str | None = None
    people: list[str] | None = None
    place: str | None = None
    period_label: str | None = None
    memory_date: str | None = None
    month: str | None = None
    notes: str | None = None


def _check_month(month: str | None) -> None:
    from .. import eras
    if month and not eras.MONTH.fullmatch(month):
        raise HTTPException(400, "Month must look like 2022-03")


def _check_kind(kind: str | None) -> None:
    if kind is not None and kind not in memory_graph.KINDS:
        raise HTTPException(400, f"kind must be one of {', '.join(memory_graph.KINDS)}")


@app.get("/api/memories")
def list_memories(q: str = "", kind: str = "", conn: sqlite3.Connection = Conn):
    rows = conn.execute(
        """SELECT m.*, (SELECT COUNT(*) FROM track_memories tm WHERE tm.memory_id = m.memory_id) AS tracks
           FROM memories m
           WHERE (? = '' OR m.title LIKE ? OR m.people_json LIKE ? OR m.place LIKE ? OR m.period_label LIKE ?)
             AND (? = '' OR m.kind = ?)
           ORDER BY m.updated_at_utc DESC LIMIT 500""",
        (q, *[f"%{q}%"] * 4, kind, kind)).fetchall()
    totals = memory_graph.rollup_counts(conn)
    parents: dict[str, list[dict]] = {}
    for r in conn.execute("SELECT l.child_id, m.memory_id, m.title FROM memory_links l "
                          "JOIN memories m ON m.memory_id = l.parent_id ORDER BY m.title"):
        parents.setdefault(r["child_id"], []).append({"memory_id": r["memory_id"], "title": r["title"]})
    return [{**_memory(r), "tracks_total": totals.get(r["memory_id"], r["tracks"]),
             "parents": parents.get(r["memory_id"], [])} for r in rows]


@app.post("/api/memories")
def create_memory(body: MemoryIn, conn: sqlite3.Connection = Conn):
    if not body.title.strip():
        raise HTTPException(400, "Title required")
    _check_kind(body.kind)
    _check_month(body.month)
    mid, now = db.new_id(), db.utc_now()
    conn.execute(
        """INSERT INTO memories(memory_id, title, kind, people_json, place, period_label, memory_date, month, notes,
             created_at_utc, updated_at_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (mid, body.title.strip(), body.kind, json.dumps(body.people, ensure_ascii=False), body.place,
         body.period_label, body.memory_date, body.month, body.notes, now, now))
    for tid in body.track_ids:
        conn.execute("INSERT OR IGNORE INTO track_memories(track_id, memory_id) VALUES (?, ?)", (tid, mid))
    conn.commit()
    return get_memory(mid, conn)


@app.get("/api/memories/{memory_id}")
def get_memory(memory_id: str, conn: sqlite3.Connection = Conn):
    row = conn.execute("SELECT * FROM memories WHERE memory_id = ?", (memory_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Memory not found")
    tracks = conn.execute(
        f"""SELECT {TRACK_COLS} FROM tracks t JOIN track_memories tm USING (track_id)
            LEFT JOIN track_love l USING (track_id) WHERE tm.memory_id = ?""", (memory_id,)).fetchall()
    # Songs that come from sub-memories (Norway gets Lofoten's), with where they come from.
    rolled = memory_graph.rollup_track_ids(conn, memory_id)
    inherited_ids = [tid for tid, mid in rolled.items() if mid != memory_id]
    titles = {r[0]: r[1] for r in conn.execute("SELECT memory_id, title FROM memories")}
    inherited = []
    if inherited_ids:
        q = ",".join("?" * len(inherited_ids))
        inherited = [{**dict(t), "via": titles.get(rolled[t["track_id"]])} for t in conn.execute(
            f"""SELECT {TRACK_COLS} FROM tracks t LEFT JOIN track_love l USING (track_id)
                WHERE t.track_id IN ({q}) ORDER BY t.artist, t.title""", inherited_ids)]

    def links(sql: str) -> list[dict]:
        return [dict(r) for r in conn.execute(sql, (memory_id,))]

    totals = memory_graph.rollup_counts(conn)
    children = links("""SELECT m.memory_id, m.title, m.kind FROM memory_links l
                        JOIN memories m ON m.memory_id = l.child_id WHERE l.parent_id = ? ORDER BY m.title""")
    return {**_memory(row), "tracks": [dict(t) for t in tracks], "inherited_tracks": inherited,
            "parents": links("""SELECT m.memory_id, m.title, m.kind FROM memory_links l
                                JOIN memories m ON m.memory_id = l.parent_id WHERE l.child_id = ? ORDER BY m.title"""),
            "children": [{**c, "tracks_total": totals.get(c["memory_id"], 0)} for c in children],
            "related": memory_graph.related(conn, memory_id)}


@app.patch("/api/memories/{memory_id}")
def patch_memory(memory_id: str, body: MemoryPatch, conn: sqlite3.Connection = Conn):
    get_memory(memory_id, conn)
    fields = body.model_dump(exclude_unset=True)
    _check_kind(fields.get("kind"))
    _check_month(fields.get("month"))
    if fields.get("kind") == "person" and conn.execute(
            "SELECT 1 FROM memory_links WHERE parent_id = ? OR child_id = ?", (memory_id, memory_id)).fetchone():
        raise HTTPException(400, "Remove its 'part of' links first: people aren't part of a place")
    if "people" in fields:
        fields["people_json"] = json.dumps(fields.pop("people") or [], ensure_ascii=False)
    if fields:
        fields["updated_at_utc"] = db.utc_now()
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(f"UPDATE memories SET {sets} WHERE memory_id = ?", (*fields.values(), memory_id))
        conn.commit()
    return get_memory(memory_id, conn)


@app.delete("/api/memories/{memory_id}")
def delete_memory(memory_id: str, conn: sqlite3.Connection = Conn):
    conn.execute("DELETE FROM memories WHERE memory_id = ?", (memory_id,))
    conn.commit()
    return {"ok": True}


class ParentIn(BaseModel):
    parent_id: str


@app.post("/api/memories/{memory_id}/parents")
def add_parent(memory_id: str, body: ParentIn, conn: sqlite3.Connection = Conn):
    try:
        memory_graph.add_link(conn, body.parent_id, memory_id)
    except memory_graph.LinkError as e:
        raise HTTPException(400, str(e)) from e
    conn.commit()
    return get_memory(memory_id, conn)


@app.delete("/api/memories/{memory_id}/parents/{parent_id}")
def remove_parent(memory_id: str, parent_id: str, conn: sqlite3.Connection = Conn):
    memory_graph.remove_link(conn, parent_id, memory_id)
    conn.commit()
    return get_memory(memory_id, conn)


@app.get("/api/eras")
def get_eras(conn: sqlite3.Connection = Conn):
    from .. import eras
    return eras.eras(conn)


class EraIn(BaseModel):
    title: str


@app.put("/api/eras/{start}")
def name_era(start: str, body: EraIn, conn: sqlite3.Connection = Conn):
    from .. import eras
    try:
        eras.rename(conn, start, body.title)
    except KeyError:
        raise HTTPException(404, "That era has moved: reload the page") from None
    return {"ok": True}


@app.get("/api/moments")
def get_moments(limit: int = 10, conn: sqlite3.Connection = Conn):
    from .. import moments
    return moments.moments(conn, min(max(limit, 1), 50))


class MomentIn(BaseModel):
    key: str
    skip: bool = False
    memory_id: str | None = None      # an existing memory, or a new one:
    title: str = ""
    kind: str = "other"
    notes: str = ""
    month: str | None = None          # for "when was this?"


@app.post("/api/moments")
def answer_moment(body: MomentIn, conn: sqlite3.Connection = Conn):
    from .. import moments
    _check_kind(body.kind)
    _check_month(body.month)
    try:
        return {"memory_id": moments.answer(conn, body.key, skip=body.skip, memory_id=body.memory_id, title=body.title,
                                            kind=body.kind, notes=body.notes, month=body.month)}
    except KeyError:
        raise HTTPException(404, "That moment is already answered") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


# ------------------------------------------------------------------ looking back
@app.get("/api/on-this-day")
def on_this_day(day: date | None = None, conn: sqlite3.Connection = Conn):
    return looking_back.on_this_day(conn, day)


@app.get("/api/people-and-places")
def people_and_places(conn: sqlite3.Connection = Conn):
    return looking_back.people_and_places(conn)


@app.get("/api/memories/{memory_id}/story")
def memory_story(memory_id: str, conn: sqlite3.Connection = Conn):
    try:
        return looking_back.story(conn, memory_id)
    except KeyError:
        raise HTTPException(404, "Memory not found") from None


@app.get("/api/letter")
def monthly_letter(month: str | None = None, conn: sqlite3.Connection = Conn):
    try:
        return looking_back.letter(conn, month)
    except KeyError:
        raise HTTPException(404, "There is no letter for that month") from None


class CapsuleIn(BaseModel):
    title: str
    message: str = ""
    opens_on: date


@app.get("/api/capsules")
def list_capsules(conn: sqlite3.Connection = Conn):
    return looking_back.capsules(conn)


@app.post("/api/capsules")
def seal_capsule(body: CapsuleIn, conn: sqlite3.Connection = Conn):
    try:
        return {"capsule_id": looking_back.seal(conn, body.title, body.message, body.opens_on)}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/capsules/{capsule_id}/open")
def open_capsule(capsule_id: str, conn: sqlite3.Connection = Conn):
    try:
        return looking_back.open_capsule(conn, capsule_id)
    except KeyError:
        raise HTTPException(404, "Capsule not found") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.delete("/api/capsules/{capsule_id}")
def delete_capsule(capsule_id: str, conn: sqlite3.Connection = Conn):
    conn.execute("DELETE FROM capsules WHERE capsule_id = ?", (capsule_id,))
    conn.commit()
    return {"ok": True}


@app.get("/api/memory-suggestions")
def memory_suggestions(conn: sqlite3.Connection = Conn):
    return memory_graph.suggestions(conn)


class SuggestionIn(BaseModel):
    parent_id: str
    child_id: str
    action: str   # accept | reverse | ignore


@app.post("/api/memory-suggestions")
def decide_memory_suggestion(body: SuggestionIn, conn: sqlite3.Connection = Conn):
    try:
        if body.action == "accept":
            memory_graph.add_link(conn, body.parent_id, body.child_id)
        elif body.action == "reverse":
            memory_graph.add_link(conn, body.child_id, body.parent_id)
            memory_graph.dismiss(conn, body.parent_id, body.child_id)
        elif body.action == "ignore":
            memory_graph.dismiss(conn, body.parent_id, body.child_id)
        else:
            raise HTTPException(400, "action must be accept, reverse or ignore")
    except memory_graph.LinkError as e:
        raise HTTPException(400, str(e)) from e
    conn.commit()
    return memory_graph.suggestions(conn)


class LinkIn(BaseModel):
    track_id: str


@app.post("/api/memories/{memory_id}/tracks")
def link_track(memory_id: str, body: LinkIn, conn: sqlite3.Connection = Conn):
    get_memory(memory_id, conn)
    _track_or_404(conn, body.track_id)
    conn.execute("INSERT OR IGNORE INTO track_memories(track_id, memory_id) VALUES (?, ?)",
                 (body.track_id, memory_id))
    conn.execute("UPDATE memories SET updated_at_utc = ? WHERE memory_id = ?", (db.utc_now(), memory_id))
    conn.commit()
    return get_memory(memory_id, conn)


@app.delete("/api/memories/{memory_id}/tracks/{track_id}")
def unlink_track(memory_id: str, track_id: str, conn: sqlite3.Connection = Conn):
    conn.execute("DELETE FROM track_memories WHERE memory_id = ? AND track_id = ?", (memory_id, track_id))
    conn.commit()
    return get_memory(memory_id, conn)


# ------------------------------------------------------------------ review
@app.get("/api/review")
def get_review(conn: sqlite3.Connection = Conn):
    return {"matches": pipeline.review_items(conn), "channels": pipeline.non_music_channels(conn),
            "ignored_channels": pipeline.ignored_channels(conn), "totals": pipeline.review_totals(conn),
            "categories": {**pipeline.ignored_categories(conn), "key_set": bool(listening.api_key(conn)),
                           "imported": pipeline.imported_by_category(conn),
                           "to_look_up": len(listening.videos_to_fetch(conn))}}


class ReviewIn(BaseModel):
    action: str  # same | different | ignore | fix
    artist: str | None = None
    title: str | None = None


@app.post("/api/review/{staging_id}")
def post_review(staging_id: str, body: ReviewIn, conn: sqlite3.Connection = Conn):
    try:
        pipeline.resolve_review(conn, staging_id, body.action, body.artist, body.title)
    except KeyError as e:
        raise HTTPException(404, "Item not found") from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True}


class ChannelIn(BaseModel):
    channel: str | None
    is_music: bool


@app.post("/api/review-channels")
def post_channel(body: ChannelIn, conn: sqlite3.Connection = Conn):
    n = pipeline.decide_channel(conn, body.channel, body.is_music)
    if not body.is_music:
        listening.estimate(conn)
    return {"updated": n}


class ChannelNameIn(BaseModel):
    channel: str


@app.post("/api/review-categories/remove-channel")
def remove_imported_channel(body: ChannelNameIn, conn: sqlite3.Connection = Conn):
    """A channel imported because YouTube files it under Music isn't music: take its plays out."""
    n = pipeline.remove_imported_channel(conn, body.channel)
    listening.estimate(conn)
    return {"updated": n}


class UndoCategoryIn(BaseModel):
    category: int


@app.post("/api/review-categories/undo")
def undo_category(body: UndoCategoryIn, conn: sqlite3.Connection = Conn):
    """Stop setting a YouTube category aside; its videos come back to Review."""
    n = pipeline.undo_ignored_category(conn, body.category)
    return {"updated": n}


class UndoChannelIn(BaseModel):
    channel: str


@app.post("/api/review-channels/undo")
def undo_channel(body: UndoChannelIn, conn: sqlite3.Connection = Conn):
    """Stop ignoring a channel; its videos come back to Review."""
    n = pipeline.undo_ignored_channel(conn, body.channel)
    listening.estimate(conn)
    return {"updated": n}


# ------------------------------------------------------------------ imports & sync
@app.post("/api/imports")
def upload_import(file: UploadFile, account: str = Form(""), conn: sqlite3.Connection = Conn):
    name = Path(file.filename or "upload").name
    if Path(name).suffix.lower() not in (".json", ".zip", ".xlsx", ".xlsm", ".html"):
        raise HTTPException(400, "Upload a .json, .html, .zip or .xlsx export")
    upload_dir = db.db_path().parent / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest = upload_dir / f"{int(time.time())}_{name}"
    with open(dest, "wb") as out:
        shutil.copyfileobj(file.file, out)
    try:
        results = pipeline.import_path(conn, dest, account=account)
    except pipeline.NothingToImport as e:
        raise HTTPException(400, e.describe(source=name)) from e   # original name, not the copy
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    # Show the original file name, not the timestamped copy kept in data/uploads/
    return [{"file": name if n == dest.name else n, **r.as_dict()} for n, r in results]


@app.get("/api/sync")
def sync_status(conn: sqlite3.Connection = Conn):
    sources = [dict(r) for r in conn.execute("SELECT * FROM sync_sources ORDER BY source_type")]
    runs = [dict(r) for r in conn.execute("SELECT * FROM sync_runs ORDER BY started_at_utc DESC LIMIT 20")]
    now = db.from_iso(db.utc_now())
    warnings = []
    latest = {fam: pipeline._latest_play(conn, plats) for fam, plats in pipeline.PLATFORM_FAMILY.items()}
    for fam, last in latest.items():
        if last and now - db.from_iso(last) > timedelta(days=30):
            days = (now - db.from_iso(last)).days
            what = "request Spotify 'Account data'" if fam == "spotify" else "request a YouTube Takeout"
            warnings.append(f"{'Spotify' if fam == 'spotify' else 'YouTube'} data is {days} days old — {what}.")
    g = google_sync.status(conn)
    if g["client_set"] and not g["connected"] and g["last_error"]:
        warnings.append(f"YouTube sync stopped: {g['last_error']} (Settings → YouTube sync).")
    elif g["connected"] and g["consent_days_left"] is not None and g["consent_days_left"] <= 1:
        warnings.append("Google access for the YouTube sync ends within a day — reconnect in Settings → YouTube sync.")
    elif g["connected"] and g["last_error"] and g["last_success_at"] and \
            now - db.from_iso(g["last_success_at"]) > timedelta(days=3):
        warnings.append(f"YouTube sync has been failing for 3 days: {g['last_error']}")
    lb = listenbrainz_sync.status(conn)
    if lb["user"] and lb["last_error"] and (not lb["last_success_at"]
                                            or now - db.from_iso(lb["last_success_at"]) > timedelta(days=1)):
        warnings.append(f"Spotify sync (ListenBrainz) is failing: {lb['last_error']}")
    elif lb["user"] and lb["last_play_at"] and now - db.from_iso(lb["last_play_at"]) > timedelta(days=7):
        warnings.append("No Spotify plays from ListenBrainz for 7 days — check its Spotify connection "
                        "(listenbrainz.org → Settings → Music services).")
    for r in runs:
        if r["gap_detected"] and r["notes"]:
            warnings.append(r["notes"])
            break
    totals = pipeline.review_totals(conn)
    counts = {
        "review": totals["matches"],
        "non_music": totals["channels"],      # channels to decide, not individual videos
        "proposals": conn.execute("SELECT COUNT(*) FROM love_proposals WHERE status = 'pending'").fetchone()[0],
    }
    return {"sources": sources, "runs": runs, "latest_play": latest, "warnings": warnings, "counts": counts}


# ------------------------------------------------------------------ settings
EDITABLE_SETTINGS = {"display_timezone", "proposal_min_plays", "proposal_min_months", "snooze_days"}


@app.get("/api/settings")
def get_settings(conn: sqlite3.Connection = Conn):
    return {k: db.get_setting(conn, k) for k in sorted(EDITABLE_SETTINGS)}


@app.put("/api/settings")
def put_settings(body: dict[str, str], conn: sqlite3.Connection = Conn):
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    for k, v in body.items():
        if k not in EDITABLE_SETTINGS:
            raise HTTPException(400, f"Unknown setting {k}")
        if k == "display_timezone":
            try:
                ZoneInfo(v)
            except (ZoneInfoNotFoundError, ValueError) as e:
                raise HTTPException(400, f"Unknown timezone {v}") from e
        elif not v.isdigit():
            raise HTTPException(400, f"{k} must be a number")
        db.set_setting(conn, k, v)
    proposals.refresh(conn)
    return get_settings(conn)


# ------------------------------------------------------------------ backups
class FolderIn(BaseModel):
    folder: str


class RestoreIn(BaseModel):
    name: str


@app.get("/api/backups")
def get_backups(request: Request, conn: sqlite3.Connection = Conn):
    return {**backup.status(conn), "can_manage": is_local(request)}


@app.post("/api/backups")
def make_backup(request: Request, conn: sqlite3.Connection = Conn):
    try:
        backup.create("manual")
    except (OSError, sqlite3.Error, backup.BackupError) as e:
        raise HTTPException(500, f"The backup failed: {e}") from e
    backup.copy_latest(conn)
    return get_backups(request, conn)


@app.put("/api/backups/folder")
def set_backup_folder(body: FolderIn, request: Request, conn: sqlite3.Connection = Conn):
    _pc_only(request)
    try:
        backup.set_copy_folder(conn, body.folder)
    except backup.BackupError as e:
        raise HTTPException(400, str(e)) from e
    return get_backups(request, conn)


@app.post("/api/backups/restore")
def restore_backup(body: RestoreIn, request: Request):
    _pc_only(request)
    try:
        backup.restore(body.name)
    except backup.BackupError as e:
        raise HTTPException(409, str(e)) from e
    except (OSError, sqlite3.Error) as e:
        raise HTTPException(500, f"The restore failed: {e}") from e
    conn = db.connect()
    try:
        return get_backups(request, conn)
    finally:
        conn.close()


# ------------------------------------------------------------------ YouTube listening time
@app.get("/api/youtube/durations")
def youtube_status(conn: sqlite3.Connection = Conn):
    return listening.status(conn)


class KeyIn(BaseModel):
    key: str


@app.put("/api/youtube/key")
def put_youtube_key(body: KeyIn, conn: sqlite3.Connection = Conn):
    """Store (or, with an empty key, remove) the user's YouTube Data API key. Never sent back."""
    key = body.key.strip()
    if key and not listening.KEY_FORMAT.fullmatch(key):
        raise HTTPException(400, "That doesn't look like a Google API key")
    if key:
        db.set_setting(conn, listening.KEY_SETTING, key)
    else:
        conn.execute("DELETE FROM settings WHERE key = ?", (listening.KEY_SETTING,))
    conn.commit()
    return listening.status(conn)


@app.post("/api/youtube/durations")
def fetch_youtube_durations(conn: sqlite3.Connection = Conn):
    key = listening.api_key(conn)
    if not key:
        raise HTTPException(400, "Add your YouTube Data API key first")
    rep, sort = pipeline.refresh_youtube(conn, key)
    return {**rep.__dict__, "music_by_category": sort.music, "ignored_by_category": sort.ignored,
            "status": listening.status(conn)}


# ------------------------------------------------------------------ styles & countries (MusicBrainz)
@app.get("/api/enrich")
def enrich_status(conn: sqlite3.Connection = Conn):
    return {"job": enrich.job_status(), "keeps_going": jobs.wanted(conn, "musicbrainz"), **enrich.summary(conn)}


@app.post("/api/enrich")
def enrich_start(conn: sqlite3.Connection = Conn):
    jobs.start(conn, "musicbrainz")
    return enrich_status(conn)


@app.delete("/api/enrich")
def enrich_stop(conn: sqlite3.Connection = Conn):
    jobs.stop(conn, "musicbrainz")
    return enrich_status(conn)


# ------------------------------------------------------------------ songs without a style, AI suggestions
@app.get("/api/styles/missing")
def styles_missing(reason: str | None = None, limit: int = 100, offset: int = 0, conn: sqlite3.Connection = Conn):
    from .. import ai_styles
    return ai_styles.missing(conn, reason, min(max(limit, 1), 500), max(offset, 0))


@app.get("/api/not-music")
def get_not_music(limit: int = 100, offset: int = 0, conn: sqlite3.Connection = Conn):
    from .. import not_music
    return not_music.candidates(conn, min(max(limit, 1), 500), max(offset, 0))


class MusicIn(BaseModel):
    is_music: bool


@app.post("/api/not-music/{artist_key}")
def decide_not_music(artist_key: str, body: MusicIn, conn: sqlite3.Connection = Conn):
    from .. import not_music
    try:
        return not_music.decide(conn, artist_key, body.is_music)
    except KeyError:
        raise HTTPException(404, "No plays for that artist") from None


@app.get("/api/languages")
def languages_status(conn: sqlite3.Connection = Conn):
    from .. import ai_languages
    return ai_languages.status(conn)


@app.post("/api/languages")
def start_languages(conn: sqlite3.Connection = Conn):
    from .. import ai_languages, ai_styles
    if not ai_styles.api_key(conn):
        raise HTTPException(400, "Add your Gemini API key in Settings first")
    jobs.start(conn, "gemini_languages")
    return ai_languages.status(conn)


@app.delete("/api/languages")
def stop_languages(conn: sqlite3.Connection = Conn):
    from .. import ai_languages
    jobs.stop(conn, "gemini_languages")
    return ai_languages.status(conn)


@app.get("/api/styles/ai")
def ai_styles_status(conn: sqlite3.Connection = Conn):
    from .. import ai_styles
    return ai_styles.status(conn)


@app.put("/api/styles/ai/key")
def put_gemini_key(body: KeyIn, conn: sqlite3.Connection = Conn):
    """Store (or, with an empty key, remove) your Gemini API key. Never sent back."""
    from .. import ai_styles
    key = body.key.strip().strip('"\'')
    if key and not ai_styles.KEY_FORMAT.fullmatch(key):
        raise HTTPException(400, "That doesn't look like an API key: paste the key alone, without spaces")
    if key:
        problem = ai_styles.check_key(key)
        if problem:
            raise HTTPException(400, problem)
        db.set_setting(conn, ai_styles.KEY_SETTING, key)
    else:
        conn.execute("DELETE FROM settings WHERE key = ?", (ai_styles.KEY_SETTING,))
    conn.commit()
    return ai_styles.status(conn)


class ModelIn(BaseModel):
    model: str


@app.put("/api/styles/ai/model")
def put_gemini_model(body: ModelIn, conn: sqlite3.Connection = Conn):
    from .. import ai_styles
    name = body.model.strip().removeprefix("models/")
    if name and not ai_styles.MODEL_FORMAT.fullmatch(name):
        raise HTTPException(400, "That doesn't look like a Gemini model name")
    if name:
        db.set_setting(conn, ai_styles.MODEL_SETTING, name)
    else:
        conn.execute("DELETE FROM settings WHERE key = ?", (ai_styles.MODEL_SETTING,))
    conn.commit()
    return ai_styles.status(conn)


@app.post("/api/styles/ai")
def start_ai_styles(conn: sqlite3.Connection = Conn):
    from .. import ai_styles
    if not ai_styles.api_key(conn):
        raise HTTPException(400, "Add your Gemini API key first")
    jobs.start(conn, "gemini_styles")
    return ai_styles.job_status()


@app.delete("/api/styles/ai")
def stop_ai_styles(conn: sqlite3.Connection = Conn):
    from .. import ai_styles
    jobs.stop(conn, "gemini_styles")
    return ai_styles.job_status()


@app.post("/api/styles/ai/accept-all")
def accept_all_ai_styles(conn: sqlite3.Connection = Conn):
    from .. import ai_styles
    return {"accepted": ai_styles.accept_all(conn)}


class AiDecisionIn(BaseModel):
    accept: bool
    styles: list[str] | None = None


@app.post("/api/styles/ai/{artist_key}")
def decide_ai_styles(artist_key: str, body: AiDecisionIn, conn: sqlite3.Connection = Conn):
    from .. import ai_styles
    try:
        ai_styles.decide(conn, artist_key, body.accept, body.styles)
    except KeyError:
        raise HTTPException(404, "No AI suggestion for that artist") from None
    return {"ok": True}


# ------------------------------------------------------------------ Google (YouTube) sync
@app.get("/api/google")
def google_status(conn: sqlite3.Connection = Conn):
    return google_sync.status(conn)


class GoogleClientIn(BaseModel):
    client: str
    secret: str = ""


@app.put("/api/google/client")
def put_google_client(body: GoogleClientIn, conn: sqlite3.Connection = Conn):
    """Your OAuth client (the downloaded JSON, or ID + secret). Kept in the private database, never sent back."""
    try:
        google_sync.set_client(conn, body.client, body.secret)
    except google_sync.GoogleError as e:
        raise HTTPException(400, str(e)) from None
    return google_sync.status(conn)


def _callback_uri(request: Request) -> str:
    return str(request.base_url).rstrip("/") + "/api/google/callback"


@app.get("/api/google/connect")
def google_connect(request: Request, conn: sqlite3.Connection = Conn):
    """Google only sends you back to this PC (loopback), so signing in works from the PC's browser."""
    if request.url.hostname not in LOOPBACK or not is_local(request):
        raise HTTPException(400, "Connect Google from the PC (http://localhost:8765/settings)")
    try:
        return {"url": google_sync.auth_url(conn, _callback_uri(request))}
    except google_sync.GoogleError as e:
        raise HTTPException(400, str(e)) from None


@app.get("/api/google/callback", include_in_schema=False)
def google_callback(request: Request, code: str = "", state: str = "", error: str = "",
                    conn: sqlite3.Connection = Conn):
    if error:
        return RedirectResponse("/settings?google_error=" + urllib.parse.quote(f"Google: {error}"))
    try:
        google_sync.finish_auth(conn, code, state, _callback_uri(request))
    except (google_sync.GoogleError, httpx.HTTPError) as e:
        return RedirectResponse("/settings?google_error=" + urllib.parse.quote(str(e)))
    google_sync.start("first")     # first sync right away
    return RedirectResponse("/settings?google=connected")


@app.post("/api/google/sync")
def google_sync_now(conn: sqlite3.Connection = Conn):
    st = google_sync.status(conn)
    if not st["connected"]:
        raise HTTPException(400, "Connect Google first")
    if not st["job"]["running"] and not google_sync.due(conn) and not st["paused"]:
        raise HTTPException(409, f"Google allows one export per 24 h; next one after {st['next_allowed_at']}")
    google_sync.start("manual")
    return google_sync.status(conn)


class GoogleSettingsIn(BaseModel):
    account: str | None = None
    paused: bool | None = None


@app.put("/api/google/settings")
def put_google_settings(body: GoogleSettingsIn, conn: sqlite3.Connection = Conn):
    if body.account is not None:
        db.set_setting(conn, google_sync.K_ACCOUNT, pipeline.clean_account(body.account))
    if body.paused is not None:
        db.set_setting(conn, google_sync.K_PAUSED, "1" if body.paused else "0")
    conn.commit()
    return google_sync.status(conn)


@app.post("/api/google/disconnect")
def google_disconnect(conn: sqlite3.Connection = Conn):
    google_sync.disconnect(conn)
    return google_sync.status(conn)


# ------------------------------------------------------------------ ListenBrainz (Spotify) sync
@app.get("/api/listenbrainz")
def get_listenbrainz(conn: sqlite3.Connection = Conn):
    return listenbrainz_sync.status(conn)


class ListenBrainzUserIn(BaseModel):
    user: str


@app.put("/api/listenbrainz/user")
def put_listenbrainz_user(body: ListenBrainzUserIn, conn: sqlite3.Connection = Conn):
    try:
        name = listenbrainz_sync.set_user(conn, body.user)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except listenbrainz_sync.ListenBrainzError as e:
        raise HTTPException(400, str(e)) from e
    if name:
        listenbrainz_sync.start("first_sync")
    return listenbrainz_sync.status(conn)


@app.post("/api/listenbrainz/sync")
def post_listenbrainz_sync(conn: sqlite3.Connection = Conn):
    if not db.get_setting(conn, listenbrainz_sync.K_USER):
        raise HTTPException(400, "Add your ListenBrainz user name first")
    listenbrainz_sync.start("manual")
    return listenbrainz_sync.status(conn)


class ListenBrainzSettingsIn(BaseModel):
    account: str | None = None
    paused: bool | None = None


@app.put("/api/listenbrainz/settings")
def put_listenbrainz_settings(body: ListenBrainzSettingsIn, conn: sqlite3.Connection = Conn):
    if body.account is not None:
        db.set_setting(conn, listenbrainz_sync.K_ACCOUNT, pipeline.clean_account(body.account))
    if body.paused is not None:
        db.set_setting(conn, listenbrainz_sync.K_PAUSED, "1" if body.paused else "0")
    conn.commit()
    return listenbrainz_sync.status(conn)


# ------------------------------------------------------------------ frontend
@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    target = (FRONTEND_DIST / path).resolve()
    if path and target.is_file() and FRONTEND_DIST.resolve() in target.parents:
        # Hashed assets never change; everything else is rechecked so updates show at once.
        cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(target, headers={"Cache-Control": cache})
    index = FRONTEND_DIST / "index.html"
    if index.exists():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"detail": "Frontend not built. Run `npm run build` in frontend/."}, 404)
