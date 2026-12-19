"""Videos waiting in Review are sorted with YouTube's own category (10 = Music)."""

import json

import httpx

from vault import db, listening, pipeline


def entry(time, vid, title, channel):
    return {"header": "YouTube", "title": f"Watched {title}", "titleUrl": f"https://www.youtube.com/watch?v={vid}",
            "subtitles": [{"name": channel}], "time": time}


def load(conn, tmp_path, name, entries):
    f = tmp_path / name
    f.write_text(json.dumps(entries), encoding="utf-8")
    [(_, r)] = pipeline.import_path(conn, f)
    return r


CATEGORIES = {"musicvid001": "10", "gamevid0001": "20", "funnyvid001": "24"}


def fake_youtube(categories=CATEGORIES, seen=None):
    def handler(req: httpx.Request):
        assert "snippet" in req.url.params["part"]
        ids = req.url.params["id"].split(",")
        if seen is not None:
            seen.extend(ids)
        return httpx.Response(200, json={"items": [
            {"id": i, "contentDetails": {"duration": "PT3M"}, "snippet": {"categoryId": categories[i]}}
            for i in ids if i in categories]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def statuses(conn):
    return dict(conn.execute("SELECT processing_status, COUNT(*) FROM staging_raw GROUP BY 1").fetchall())


def three_videos(conn, tmp_path):
    return load(conn, tmp_path, "a.json", [
        entry("2026-01-01T10:00:00Z", "musicvid001", "Small band - New song", "Small Band"),
        entry("2026-01-01T11:00:00Z", "gamevid0001", "Speedrun part 3", "Gamer"),
        entry("2026-01-01T12:00:00Z", "funnyvid001", "Sketch", "Funny Channel")])


def test_review_is_sorted_by_category(conn, tmp_path):
    three_videos(conn, tmp_path)
    assert statuses(conn) == {"non_music_candidate": 3}
    rep = listening.fetch_durations(conn, "k" * 39, fake_youtube())
    assert rep.requested == 3                       # Review's videos are looked up too
    sort = pipeline.sort_by_category(conn)
    assert (sort.music, sort.ignored) == (1, 1)
    assert statuses(conn) == {"processed": 1, "ignored_category": 1, "non_music_candidate": 1}
    assert conn.execute("SELECT t.title FROM plays JOIN tracks t USING (track_id)").fetchone()[0] == "New song"
    assert [c["channel"] for c in pipeline.non_music_channels(conn)] == ["Funny Channel"]   # Entertainment: you decide
    cats = pipeline.ignored_categories(conn)
    assert cats["music_videos"] == 1
    assert cats["categories"] == [{"category": 20, "name": "Gaming", "videos": 1, "auto": True}]


def test_new_videos_of_known_category_are_sorted_on_import(conn, tmp_path):
    three_videos(conn, tmp_path)
    listening.fetch_durations(conn, "k" * 39, fake_youtube())
    pipeline.sort_by_category(conn)
    # e.g. a video looked up from another account's history
    conn.execute("INSERT INTO video_durations(video_id, duration_ms, fetched_at_utc, category_id, has_category) VALUES ('musicvid002', 180000, 'x', 10, 1)")
    r = load(conn, tmp_path, "b.json", [
        entry("2026-02-01T10:00:00Z", "musicvid002", "Other band - Other song", "Other Band"),
        entry("2026-02-01T11:00:00Z", "gamevid0001", "Speedrun part 3", "Gamer")])
    assert (r.music_by_category, r.ignored_by_category, r.non_music) == (1, 1, 0)
    assert any("under Music" in n for n in r.notes)
    assert conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 2
    assert pipeline.ignored_categories(conn)["music_videos"] == 2


def test_undo_category_brings_videos_back_and_stops_setting_it_aside(conn, tmp_path):
    three_videos(conn, tmp_path)
    listening.fetch_durations(conn, "k" * 39, fake_youtube())
    pipeline.sort_by_category(conn)
    assert pipeline.undo_ignored_category(conn, 20) == 1
    assert pipeline.sort_by_category(conn).ignored == 0
    assert {c["channel"] for c in pipeline.non_music_channels(conn)} == {"Gamer", "Funny Channel"}
    assert pipeline.ignored_categories(conn)["categories"] == []


def test_your_not_music_choice_wins(conn, tmp_path):
    three_videos(conn, tmp_path)
    pipeline.decide_channel(conn, "Small Band", is_music=False)
    seen = []
    listening.fetch_durations(conn, "k" * 39, fake_youtube(seen=seen))
    assert "musicvid001" not in seen                # ignored channels aren't looked up
    pipeline.sort_by_category(conn)
    assert conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 0


def test_videos_looked_up_before_categories_are_fetched_once_more(conn, tmp_path):
    three_videos(conn, tmp_path)
    conn.execute("INSERT INTO video_durations(video_id, duration_ms, fetched_at_utc) VALUES ('musicvid001', 1, 'x')")
    assert "musicvid001" in listening.videos_to_fetch(conn)
    listening.fetch_durations(conn, "k" * 39, fake_youtube())
    assert listening.videos_to_fetch(conn) == []


def test_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vault.api.app import app
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "v.db"))
    conn = db.connect()
    three_videos(conn, tmp_path)
    listening.fetch_durations(conn, "k" * 39, fake_youtube())
    pipeline.sort_by_category(conn)
    c = TestClient(app, client=("127.0.0.1", 50000))
    assert c.get("/api/review").json()["categories"]["categories"][0]["name"] == "Gaming"
    assert c.post("/api/review-categories/undo", json={"category": 20}).json() == {"updated": 1}
    assert c.get("/api/review").json()["categories"]["categories"] == []


def test_ads_without_a_channel_are_not_imported(conn, tmp_path):
    load(conn, tmp_path, "a.json", [{"header": "YouTube", "title": "Watched Download Simply Sing!",
                                     "titleUrl": "https://www.youtube.com/watch?v=musicvid001",
                                     "time": "2026-01-01T10:00:00Z"}])
    listening.fetch_durations(conn, "k" * 39, fake_youtube())
    assert pipeline.sort_by_category(conn).music == 0
    assert statuses(conn) == {"non_music_candidate": 1}


def test_remove_a_channel_imported_by_category(conn, tmp_path):
    three_videos(conn, tmp_path)
    listening.fetch_durations(conn, "k" * 39, fake_youtube())
    pipeline.sort_by_category(conn)
    assert [c["channel"] for c in pipeline.imported_by_category(conn)] == ["Small Band"]
    assert pipeline.remove_imported_channel(conn, "Small Band") == 1
    assert conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0          # nothing left pointing to it
    assert pipeline.imported_by_category(conn) == []
    assert pipeline.ignored_categories(conn)["music_videos"] == 0
    assert [c["channel"] for c in pipeline.ignored_channels(conn)] == ["Small Band"]
    # Undo puts it back in Review, to decide by hand
    pipeline.undo_ignored_channel(conn, "Small Band")
    assert "Small Band" in {c["channel"] for c in pipeline.non_music_channels(conn)}


def test_a_loved_track_is_kept_when_its_plays_are_removed(conn, tmp_path):
    three_videos(conn, tmp_path)
    listening.fetch_durations(conn, "k" * 39, fake_youtube())
    pipeline.sort_by_category(conn)
    tid = conn.execute("SELECT track_id FROM plays").fetchone()[0]
    conn.execute("INSERT INTO track_love(track_id, loved_at_utc, source_of_love) VALUES (?, 'x', 'manual')", (tid,))
    pipeline.remove_imported_channel(conn, "Small Band")
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 1
