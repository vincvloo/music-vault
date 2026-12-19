"""Channels marked "Not music" are remembered, can be undone, and still end the song before them."""

import json

from vault import db, listening, pipeline


def entry(time, vid, title, channel, header="YouTube"):
    return {"header": header, "title": f"Watched {title}", "titleUrl": f"https://www.youtube.com/watch?v={vid}",
            "subtitles": [{"name": channel}], "time": time}


def write(tmp_path, name, entries):
    path = tmp_path / name
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def statuses(conn):
    return dict(conn.execute("SELECT processing_status, COUNT(*) FROM staging_raw GROUP BY 1").fetchall())


def test_not_music_is_remembered_and_can_be_undone(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    pipeline.import_path(conn, write(tmp_path, "a.json", [
        entry("2026-01-01T10:00:00Z", "vid0000000a", "Funny cats", "Cat Channel"),
        entry("2026-01-01T11:00:00Z", "vid0000000b", "More cats", "Cat Channel")]))
    assert statuses(conn) == {"non_music_candidate": 2}

    assert pipeline.decide_channel(conn, "Cat Channel", is_music=False) == 2
    assert pipeline.ignored_channels(conn) == [{"channel": "Cat Channel", "videos": 2, "last": "2026-01-01T11:00:00Z"}]
    assert pipeline.non_music_channels(conn) == []

    # A new video of that channel (e.g. from the daily sync) is ignored without asking.
    [(_, r)] = pipeline.import_path(conn, write(tmp_path, "b.json", [
        entry("2026-01-02T10:00:00Z", "vid0000000c", "Cats again", "Cat Channel")]))
    assert (r.non_music, r.ignored_channels) == (0, 1)
    assert any("Not music" in n for n in r.notes)
    assert statuses(conn) == {"ignored_channel": 3}

    # Undo: everything goes back to Review, and new videos are asked about again.
    assert pipeline.undo_ignored_channel(conn, "Cat Channel") == 3
    assert pipeline.ignored_channels(conn) == []
    assert statuses(conn) == {"non_music_candidate": 3}
    assert pipeline.non_music_channels(conn)[0]["n"] == 3


def test_music_after_not_music_forgets_the_ignore(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    pipeline.import_path(conn, write(tmp_path, "a.json", [entry("2026-01-01T10:00:00Z", "vid0000000a", "Song", "Band")]))
    pipeline.decide_channel(conn, "Band", is_music=False)
    pipeline.undo_ignored_channel(conn, "Band")
    pipeline.decide_channel(conn, "Band", is_music=True)
    assert pipeline.channel_blocklist(conn) == set() and "Band" in pipeline.channel_whitelist(conn)
    assert conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 1


def test_ignored_videos_still_end_the_song_before_them(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    pipeline.import_path(conn, write(tmp_path, "a.json", [
        entry("2026-01-01T10:00:00Z", "vid0000000a", "Song", "Band - Topic", header="YouTube Music"),
        entry("2026-01-01T10:01:00Z", "vid0000000b", "Funny cats", "Cat Channel")]))
    pipeline.decide_channel(conn, "Cat Channel", is_music=False)
    listening.estimate(conn)
    assert conn.execute("SELECT ms_estimated FROM plays").fetchone()[0] == 60_000


def test_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vault.api.app import app
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "v.db"))
    conn = db.connect()
    pipeline.import_path(conn, write(tmp_path, "a.json", [entry("2026-01-01T10:00:00Z", "vid0000000a", "Cats", "Cat Channel")]))
    c = TestClient(app, client=("127.0.0.1", 50000))
    c.post("/api/review-channels", json={"channel": "Cat Channel", "is_music": False})
    assert c.get("/api/review").json()["ignored_channels"][0]["channel"] == "Cat Channel"
    assert c.post("/api/review-channels/undo", json={"channel": "Cat Channel"}).json() == {"updated": 1}
    assert c.get("/api/review").json()["ignored_channels"] == []
