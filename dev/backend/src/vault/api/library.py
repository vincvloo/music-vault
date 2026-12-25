"""API: your playlists, search, artist pages, versions of a song, year in review, dates of memories."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import artist_page, db, eras, moments, saved_playlists, search, versions, year_review
from ..cache import cached


def get_conn() -> Iterator[sqlite3.Connection]:
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


Conn = Depends(get_conn)
router = APIRouter(prefix="/api")


@router.get("/search")
def get_search(q: str = "", conn: sqlite3.Connection = Conn):
    return search.find(conn, q[:100])


@router.get("/artists/{name:path}")
def get_artist(name: str, conn: sqlite3.Connection = Conn):
    try:
        return cached(conn, ("artist", artist_page.compact(name)), lambda: artist_page.page(conn, name))
    except KeyError:
        raise HTTPException(404, "This artist isn't in your vault") from None


@router.get("/year")
def get_year(year: int | None = None, conn: sqlite3.Connection = Conn):
    try:
        return cached(conn, ("year", year), lambda: year_review.review(conn, year))
    except KeyError:
        raise HTTPException(404, "No music that year") from None


# ------------------------------------------------------------------ versions of a song
class VersionIn(BaseModel):
    same_as: str | None = None
    automatic: bool = False


@router.get("/versions")
def get_versions(limit: int = 50, offset: int = 0, conn: sqlite3.Connection = Conn):
    limit, offset = min(max(limit, 1), 200), max(offset, 0)
    return cached(conn, ("versions", limit, offset), lambda: versions.every(conn, limit, offset))


@router.get("/tracks/{track_id}/versions")
def get_track_versions(track_id: str, conn: sqlite3.Connection = Conn):
    try:
        return versions.of(conn, track_id)
    except KeyError:
        raise HTTPException(404, "Track not found") from None


@router.put("/tracks/{track_id}/versions")
def put_track_version(track_id: str, body: VersionIn, conn: sqlite3.Connection = Conn):
    try:
        versions.choose(conn, track_id, body.same_as, body.automatic)
    except KeyError:
        raise HTTPException(404, "Track not found") from None
    return {"ok": True}


# ------------------------------------------------------------------ memories without a date
class DateIn(BaseModel):
    month: str | None = None        # null: it has no date


@router.get("/undated-memories")
def get_undated(conn: sqlite3.Connection = Conn):
    return moments.undated(conn)


@router.post("/undated-memories/{memory_id}")
def post_undated(memory_id: str, body: DateIn, conn: sqlite3.Connection = Conn):
    if body.month and not eras.MONTH.fullmatch(body.month):
        raise HTTPException(400, "Month must look like 2022-03")
    try:
        moments.settle_date(conn, memory_id, body.month)
    except KeyError:
        raise HTTPException(404, "Memory not found") from None
    return {"ok": True}


# ------------------------------------------------------------------ your playlists
class PlaylistIn(BaseModel):
    title: str
    track_ids: list[str] = []
    source: dict[str, Any] | None = None


class PlaylistPatch(BaseModel):
    title: str | None = None
    track_ids: list[str] | None = None        # the same songs, in another order


def _playlist(conn: sqlite3.Connection, action) -> dict:
    try:
        playlist_id = action()
        return saved_playlists.one(conn, playlist_id)
    except KeyError:
        raise HTTPException(404, "That playlist, or what it was made from, no longer exists") from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/my-playlists")
def get_playlists(track_id: str | None = None, conn: sqlite3.Connection = Conn):
    return saved_playlists.every(conn, track_id)


@router.post("/my-playlists")
def create_playlist(body: PlaylistIn, conn: sqlite3.Connection = Conn):
    return _playlist(conn, lambda: saved_playlists.create(conn, body.title, body.track_ids, body.source))


@router.get("/my-playlists/{playlist_id}")
def get_playlist(playlist_id: str, conn: sqlite3.Connection = Conn):
    return _playlist(conn, lambda: playlist_id)


@router.patch("/my-playlists/{playlist_id}")
def patch_playlist(playlist_id: str, body: PlaylistPatch, conn: sqlite3.Connection = Conn):
    def act():
        if body.title is not None:
            saved_playlists.rename(conn, playlist_id, body.title)
        if body.track_ids is not None:
            saved_playlists.reorder(conn, playlist_id, body.track_ids)
        return playlist_id
    return _playlist(conn, act)


@router.delete("/my-playlists/{playlist_id}")
def delete_playlist(playlist_id: str, conn: sqlite3.Connection = Conn):
    saved_playlists.delete(conn, playlist_id)
    return {"ok": True}


@router.put("/my-playlists/{playlist_id}/tracks/{track_id}")
def add_to_playlist(playlist_id: str, track_id: str, conn: sqlite3.Connection = Conn):
    return _playlist(conn, lambda: saved_playlists.add(conn, playlist_id, track_id) or playlist_id)


@router.delete("/my-playlists/{playlist_id}/tracks/{track_id}")
def remove_from_playlist(playlist_id: str, track_id: str, conn: sqlite3.Connection = Conn):
    return _playlist(conn, lambda: saved_playlists.remove(conn, playlist_id, track_id) or playlist_id)
