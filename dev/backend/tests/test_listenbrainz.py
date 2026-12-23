"""Spotify plays through ListenBrainz: parsing, hourly sync, and no double count with exports."""

import json

import httpx
import pytest

from vault import db, listenbrainz_sync, pipeline
from vault.parsers import listenbrainz

T0 = 1797703200   # 2026-12-19T18:00:00Z


def listen(ts, artist, title, track_id="5eFxwmqKrHpSQDOEIFYlgY", service="spotify.com", duration=231400, msid=None):
    return {"listened_at": ts, "recording_msid": msid or f"msid-{ts}",
            "track_metadata": {"artist_name": artist, "track_name": title, "release_name": "Album",
                               "additional_info": {"artist_names": [artist.split(",")[0]], "music_service": service,
                                                   "duration_ms": duration,
                                                   "spotify_id": f"https://open.spotify.com/track/{track_id}"}}}


def fake_lb(listens, seen=None, missing=False):
    def handler(req: httpx.Request):
        if seen is not None:
            seen.append(dict(req.url.params))
        if missing:
            return httpx.Response(404, json={"error": "Cannot find user"})
        if req.url.path.endswith("/listen-count"):
            return httpx.Response(200, json={"payload": {"count": len(listens)}})
        lo = int(req.url.params.get("min_ts", 0))
        hi = int(req.url.params.get("max_ts", 10**12))
        page = sorted((x for x in listens if lo < x["listened_at"] < hi), key=lambda x: -x["listened_at"])
        return httpx.Response(200, json={"payload": {"listens": page[:int(req.url.params["count"])]}})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_parse_keeps_spotify_only():
    recs = list(listenbrainz.parse_listens([
        listen(T0, "M83, Bruit ≤", "Radar, Far, Gone"),
        listen(T0 + 600, "Someone", "A video", service="youtube.com", track_id="x")]))
    assert len(recs) == 1
    r = recs[0]
    assert (r.artist, r.platform, r.spotify_uri, r.played_at_utc) == \
        ("M83", "spotify", "spotify:track:5eFxwmqKrHpSQDOEIFYlgY", "2026-12-19T18:00:00Z")


def test_user_name_from_a_profile_link():
    assert listenbrainz_sync.clean_user("https://listenbrainz.org/user/HumanFIshStick/") == "HumanFIshStick"
    with pytest.raises(ValueError):
        listenbrainz_sync.clean_user("not/a name?")


def test_unknown_user_is_refused(conn):
    with pytest.raises(listenbrainz_sync.ListenBrainzError):
        listenbrainz_sync.set_user(conn, "nobody", fake_lb([], missing=True))


def test_sync_imports_then_only_asks_for_new_listens(conn):
    plays = [listen(T0 + i * 300, f"Artist {i}", f"Song {i}", track_id=f"{i:022d}") for i in range(3)]
    listenbrainz_sync.set_user(conn, "me", fake_lb(plays))
    r = listenbrainz_sync.sync(conn, fake_lb(plays))
    assert r.plays_added == 3
    assert conn.execute("SELECT COUNT(*) FROM plays WHERE platform = 'spotify'").fetchone()[0] == 3
    seen = []
    plays.append(listen(T0 + 3600, "Late", "Arrival", track_id="9" * 22))
    r = listenbrainz_sync.sync(conn, fake_lb(plays, seen))
    assert r.plays_added == 1 and r.already_imported == 3
    assert int(seen[0]["min_ts"]) == T0 + 600 - 86400     # newest seen, minus a day for late arrivals
    st = listenbrainz_sync.status(conn)
    assert st["plays"] == 4 and st["last_error"] is None and st["next_allowed_at"]
    assert not listenbrainz_sync.due(conn)


def test_pages_through_a_long_history(conn, monkeypatch):
    monkeypatch.setattr(listenbrainz_sync, "PAGE", 2)
    plays = [listen(T0 + i * 300, f"Artist {i}", f"Song {i}", track_id=f"{i:022d}") for i in range(5)]
    db.set_setting(conn, listenbrainz_sync.K_USER, "me")
    assert listenbrainz_sync.sync(conn, fake_lb(plays)).plays_added == 5


def test_plays_go_to_the_main_account_by_default(conn, tmp_path):
    f = tmp_path / "w.json"
    f.write_text(json.dumps([{"header": "YouTube Music", "title": "Watched X", "time": "2026-01-01T10:00:00Z",
                              "titleUrl": "https://music.youtube.com/watch?v=aaaaaaaaaaa", "subtitles": [{"name": "A - Topic"}]}]))
    pipeline.import_path(conn, f, account="Vincent")
    db.set_setting(conn, listenbrainz_sync.K_USER, "me")
    listenbrainz_sync.sync(conn, fake_lb([listen(T0, "Three Days Grace", "Animal I Have Become")]))
    assert conn.execute("SELECT account FROM plays WHERE platform = 'spotify'").fetchone()[0] == "Vincent"


def extended(ts_end, ms, track_id="5eFxwmqKrHpSQDOEIFYlgY", artist="Three Days Grace", title="Animal I Have Become"):
    return {"ts": ts_end, "ms_played": ms, "master_metadata_track_name": title,
            "master_metadata_album_artist_name": artist, "master_metadata_album_album_name": "One-X",
            "spotify_track_uri": f"spotify:track:{track_id}", "platform": "android", "conn_country": "BE"}


@pytest.mark.parametrize("lb_time", ["start", "end"])
def test_export_and_listenbrainz_are_the_same_play(conn, tmp_path, lb_time):
    # Spotify's export: ended 18:03:51 after 231 s. ListenBrainz may date it at the start or the end.
    ts = T0 if lb_time == "start" else T0 + 231
    db.set_setting(conn, listenbrainz_sync.K_USER, "me")
    listenbrainz_sync.sync(conn, fake_lb([listen(ts, "Three Days Grace", "Animal I Have Become")]))
    f = tmp_path / "Streaming_History_Audio_2026.json"
    f.write_text(json.dumps([extended("2026-12-19T18:03:51Z", 231000)]))
    [(_, r)] = pipeline.import_path(conn, f)
    assert (r.plays_added, r.duplicates_skipped) == (0, 1)
    p = conn.execute("SELECT source_type, played_at_utc, ms_played FROM plays").fetchall()
    assert [tuple(x) for x in p] == [("spotify_extended", "2026-12-19T18:00:00Z", 231000)]


def test_a_song_played_twice_in_a_row_stays_two_plays(conn, tmp_path):
    db.set_setting(conn, listenbrainz_sync.K_USER, "me")
    listenbrainz_sync.sync(conn, fake_lb([listen(T0, "Three Days Grace", "Animal I Have Become"),
                                          listen(T0 + 232, "Three Days Grace", "Animal I Have Become")]))
    f = tmp_path / "Streaming_History_Audio_2026.json"
    f.write_text(json.dumps([extended("2026-12-19T18:03:51Z", 231000), extended("2026-12-19T18:07:43Z", 231000)]))
    pipeline.import_path(conn, f)
    rows = conn.execute("SELECT source_type FROM plays ORDER BY played_at_utc").fetchall()
    assert [r[0] for r in rows] == ["spotify_extended", "spotify_extended"]


def test_listenbrainz_after_the_export_is_not_counted_twice(conn, tmp_path):
    f = tmp_path / "Streaming_History_Audio_2026.json"
    f.write_text(json.dumps([extended("2026-12-19T18:03:51Z", 231000)]))
    pipeline.import_path(conn, f)
    db.set_setting(conn, listenbrainz_sync.K_USER, "me")
    r = listenbrainz_sync.sync(conn, fake_lb([listen(T0 + 231, "Three Days Grace", "Animal I Have Become")]))
    assert (r.plays_added, r.duplicates_skipped) == (0, 1)


def test_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vault.api.app import app
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "v.db"))
    monkeypatch.setattr(listenbrainz_sync, "start", lambda trigger="manual": True)
    monkeypatch.setattr(listenbrainz_sync, "set_user", lambda conn, text: db.set_setting(conn, listenbrainz_sync.K_USER, text) or text)
    c = TestClient(app, client=("127.0.0.1", 50000))
    assert c.post("/api/listenbrainz/sync").status_code == 400
    assert c.put("/api/listenbrainz/user", json={"user": "me"}).json()["user"] == "me"
    assert c.put("/api/listenbrainz/settings", json={"paused": True, "account": "Vincent"}).json()["paused"] is True
    assert c.get("/api/listenbrainz").json()["account"] == "Vincent"


def test_first_sync_is_not_a_gap_after_youtube_plays(conn, tmp_path):
    f = tmp_path / "w.json"
    f.write_text(json.dumps([{"header": "YouTube Music", "title": "Watched X", "time": "2026-12-19T16:00:00Z",
                              "titleUrl": "https://music.youtube.com/watch?v=aaaaaaaaaaa", "subtitles": [{"name": "A - Topic"}]}]))
    pipeline.import_path(conn, f)
    db.set_setting(conn, listenbrainz_sync.K_USER, "me")
    assert listenbrainz_sync.sync(conn, fake_lb([listen(T0, "Three Days Grace", "Animal I Have Become")])).gap_detected is False
