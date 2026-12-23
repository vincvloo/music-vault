"""Playlists: similar music, old love, to rediscover, by type and sub-type."""

import json
from datetime import UTC, datetime

from vault import playlists, styles
from vault.playlists import Filters

NOW = datetime(2026, 12, 20, tzinfo=UTC)


def song(conn, tid, artist, title, genre=None, subs=(), year=None, loved=False, plays=(), video=None):
    conn.execute("""INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc,
                                       primary_style, secondary_styles_json, release_year, youtube_video_id)
                    VALUES (?, ?, ?, ?, ?, '2020-01-01T00:00:00Z', ?, ?, ?, ?)""",
                 (tid, artist, title, f"{artist}::{title}", f"{artist} {title}", genre, json.dumps(list(subs)), year, video))
    if loved:
        conn.execute("INSERT INTO track_love(track_id, is_loved, loved_at_utc, source_of_love) VALUES (?, 1, '2020-01-01T00:00:00Z', 'manual')", (tid,))
    for i, at in enumerate(plays):
        conn.execute("""INSERT INTO plays(play_id, track_id, played_at_utc, platform, source_type, timestamp_precision)
                        VALUES (?, ?, ?, 'youtube_music', 'test', 'second')""", (f"{tid}-{i}", tid, at))


def fill(conn):
    song(conn, "a1", "Alpha", "Loud", "Rock", ["Alternative rock", "Hard rock"], 2008, loved=True,
         plays=["2024-01-01T10:00:00Z"], video="vid_a1")
    song(conn, "a2", "Alpha", "Louder", "Rock", ["Alternative rock", "Hard rock"], 2010,
         plays=[f"2025-0{m}-01T10:00:00Z" for m in range(1, 7)], video="vid_a2")
    song(conn, "b1", "Beta", "Calm", "Rock", ["Alternative rock", "Indie rock"], 2019,
         plays=["2026-12-19T10:00:00Z", "2026-12-19T10:05:00Z"])
    song(conn, "c1", "Gamma", "Beat", "Hip-hop", ["Rap"], 2021, plays=["2024-01-01T10:04:00Z"])
    song(conn, "d1", "Delta", "Never", "Pop", ["Pop"], loved=True)


def test_ready_made(conn):
    fill(conn)
    old = playlists.playlist(conn, "old_love", now=NOW)
    assert [t["track_id"] for t in old["tracks"]] == ["a1", "d1"]           # loved, quiet for a year (or never played)
    again = playlists.playlist(conn, "rediscover", now=NOW)
    assert [t["track_id"] for t in again["tracks"]] == ["a2"]               # 6 plays, silent since June 2025
    assert "6 plays" in again["tracks"][0]["reason"]
    assert playlists.playlist(conn, "recent_favourites", now=NOW)["tracks"][0]["track_id"] == "b1"
    assert playlists.playlist(conn, "most_played", now=NOW)["youtube_ids"] == ["vid_a2", "vid_a1"]


def test_type_and_subtype(conn):
    fill(conn)
    rock = playlists.playlist(conn, "all", Filters(type="Rock"), now=NOW)
    assert rock["count"] == 3
    sub = playlists.playlist(conn, "all", Filters(type="Rock", sub="indie rock"), now=NOW)
    assert [t["track_id"] for t in sub["tracks"]] == ["b1"] and sub["title"] == "indie rock"
    assert playlists.playlist(conn, "all", Filters(decade=2000), now=NOW)["count"] == 1
    tree = playlists.overview(conn, now=NOW)
    assert tree["types"][0]["type"] == "Rock"
    assert {s["style"] for s in tree["types"][0]["subtypes"]} == {"Alternative rock"}   # 3+ songs only
    assert [r["kind"] for r in tree["ready"]][:2] == ["old_love", "rediscover"]


def test_similar(conn):
    fill(conn)
    like = playlists.playlist(conn, "similar", track_id="a1", now=NOW)
    ids = [t["track_id"] for t in like["tracks"]]
    assert ids[0] == "a2" and "b1" in ids                     # same styles; then shared styles
    assert "c1" in ids                                         # played in the same session, no style in common
    assert "Shares" in like["tracks"][0]["reason"]
    by_artist = playlists.playlist(conn, "similar", artist="Alpha", now=NOW)
    assert all(t["artist"] != "Alpha" for t in by_artist["tracks"]) and by_artist["tracks"][0]["track_id"] == "b1"


def test_style_keys_ignore_case():
    assert styles.style_key("Indie Rock") == styles.style_key("indie-rock")
