"""FastAPI app: JSON API under /api, built frontend everywhere else."""

from __future__ import annotations

import json
import shutil
import sqlite3
import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from .. import db, listening, memory_graph, metrics, pipeline, proposals
from . import auth

app = FastAPI(title="Music Vault", docs_url="/api/docs", openapi_url="/api/openapi.json")
FRONTEND_DIST = db.PROJECT_ROOT / "frontend" / "dist"
_failed_logins: dict[str, list[float]] = {}


def get_conn() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


Conn = Depends(get_conn)


LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def is_local(request: Request) -> bool:
    """True when the request comes from the PC itself. The PIN only guards other devices on
    the Wi-Fi: someone at the PC already has the database file. A request forwarded by a
    proxy (the Vite dev server) counts as local only if the original client was local too."""
    if not request.client or request.client.host not in LOOPBACK:
        return False
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return all(ip.strip() in LOOPBACK for ip in forwarded.split(","))
    return True


@app.middleware("http")
async def require_pin(request: Request, call_next):
    path = request.url.path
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
            "pin_set": bool(db.get_setting(conn, "pin_hash"))}


@app.post("/api/auth/login")
def login(body: PinIn, request: Request, response: Response, conn: sqlite3.Connection = Conn):
    ip = request.client.host if request.client else "?"
    recent = [t for t in _failed_logins.get(ip, []) if time.time() - t < 300]
    if len(recent) >= 5:
        raise HTTPException(429, "Too many attempts, wait 5 minutes")
    stored = db.get_setting(conn, "pin_hash")
    if not stored:
        raise HTTPException(403, "No PIN set yet: run `vault set-pin` on the PC first")
    if not auth.check_pin(body.pin, stored):
        _failed_logins[ip] = [*recent, time.time()]
        raise HTTPException(401, "Wrong PIN")
    _failed_logins.pop(ip, None)
    response.set_cookie(auth.COOKIE, auth.make_token(conn), max_age=auth.MAX_AGE,
                        httponly=True, samesite="lax")
    return {"ok": True}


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
    conn.commit()
    return list_accounts(conn)


# ------------------------------------------------------------------ tracks
TRACK_COLS = """t.track_id, t.artist, t.title, t.album, t.release_year, t.spotify_uri,
    t.youtube_video_id, t.search_fallback, t.primary_style, t.secondary_styles_json, t.style_source,
    COALESCE(l.is_loved, 0) AS loved"""


@app.get("/api/tracks")
def list_tracks(q: str = "", loved: bool = False, sort: str = "plays", limit: int = 50,
                offset: int = 0, tag: str = "", conn: sqlite3.Connection = Conn):
    where, params = ["1=1"], []
    if ":" in tag:   # "language:French", "playlist:Chill", ...
        kind, value = tag.split(":", 1)
        where.append("EXISTS (SELECT 1 FROM track_tags g WHERE g.track_id = t.track_id AND g.kind = ? AND g.value = ?)")
        params += [kind, value]
    if q:
        where.append("(t.artist LIKE ? OR t.title LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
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
    return {**t, "tags": tags, "secondary_styles": json.loads(t.pop("secondary_styles_json") or "[]"), "love": dict(love) if love else None, "proposal": dict(prop) if prop else None,
            "plays": dict(plays), "by_month": [dict(r) for r in by_month],
            "by_platform": [dict(r) for r in by_platform], "memories": [_memory(m) for m in mems]}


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
    primary_style: str | None = None
    release_year: int | None = None
    spotify_uri: str | None = None
    youtube_video_id: str | None = None


@app.patch("/api/tracks/{track_id}")
def patch_track(track_id: str, body: TrackPatch, conn: sqlite3.Connection = Conn):
    _track_or_404(conn, track_id)
    fields = body.model_dump(exclude_unset=True)
    if "primary_style" in fields:
        fields["style_source"] = "manual" if fields["primary_style"] else "unclassified"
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
    notes: str = ""
    track_ids: list[str] = []


class MemoryPatch(BaseModel):
    title: str | None = None
    kind: str | None = None
    people: list[str] | None = None
    place: str | None = None
    period_label: str | None = None
    memory_date: str | None = None
    notes: str | None = None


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
    mid, now = db.new_id(), db.utc_now()
    conn.execute(
        """INSERT INTO memories(memory_id, title, kind, people_json, place, period_label, memory_date, notes,
             created_at_utc, updated_at_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (mid, body.title.strip(), body.kind, json.dumps(body.people, ensure_ascii=False), body.place,
         body.period_label, body.memory_date, body.notes, now, now))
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
    return {"matches": pipeline.review_items(conn), "channels": pipeline.non_music_channels(conn)}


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
    return {"updated": pipeline.decide_channel(conn, body.channel, body.is_music)}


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
    for r in runs:
        if r["gap_detected"] and r["notes"]:
            warnings.append(r["notes"])
            break
    counts = {
        "review": conn.execute("SELECT COUNT(*) FROM staging_raw WHERE processing_status = 'ambiguous_review'").fetchone()[0],
        # channels to decide, not individual videos
        "non_music": conn.execute("SELECT COUNT(DISTINCT COALESCE(json_extract(payload_json, '$.subtitles[0].name'), '')) "
                                  "FROM staging_raw WHERE processing_status = 'non_music_candidate'").fetchone()[0],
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
    rep = listening.fetch_durations(conn, key)
    listening.estimate(conn)
    return {**rep.__dict__, "status": listening.status(conn)}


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
