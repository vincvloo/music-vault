import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vault import db
from vault.api import auth
from vault.api.app import app

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "api.db"))
    conn = db.connect()
    db.set_setting(conn, "pin_hash", auth.hash_pin("1234"))
    conn.close()
    with TestClient(app) as c:
        yield c


def login(c):
    assert c.post("/api/auth/login", json={"pin": "1234"}).status_code == 200


def test_pin_required(client):
    assert client.get("/api/dashboard").status_code == 401
    assert client.post("/api/auth/login", json={"pin": "0000"}).status_code == 401
    login(client)
    assert client.get("/api/dashboard").status_code == 200


def test_pc_itself_needs_no_pin(tmp_path, monkeypatch, client):
    with TestClient(app, client=("127.0.0.1", 50000)) as local:
        assert local.get("/api/dashboard").status_code == 200
        assert local.get("/api/auth/status").json()["local"] is True
        # forwarded by the dev proxy for a phone: PIN still required
        r = local.get("/api/dashboard", headers={"X-Forwarded-For": "192.168.1.42"})
        assert r.status_code == 401


def test_pc_network_address_needs_no_pin(client, monkeypatch):
    from vault.api import app as app_module
    monkeypatch.setattr(app_module, "_own", (float("inf"), {"127.0.0.1", "::1", "10.0.0.5"}))
    with TestClient(app, client=("10.0.0.5", 50000)) as pc:     # the PC, opened at http://10.0.0.5:8765
        assert pc.get("/api/dashboard").status_code == 200
    with TestClient(app, client=("10.0.0.9", 50000)) as phone:  # another device on the Wi-Fi
        assert phone.get("/api/dashboard").status_code == 401


def test_flow(client):
    login(client)
    with open(FIX / "watch-history.json", "rb") as f:
        r = client.post("/api/imports", files={"file": ("watch-history.json", f, "application/json")})
    assert r.status_code == 200, r.text
    assert r.json()[0]["plays_added"] == 4

    tracks = client.get("/api/tracks").json()
    creep = next(t for t in tracks if t["title"] == "Creep")
    assert creep["plays"] == 3

    # Two-tap memory linked to two tracks
    weird = next(t for t in tracks if t["title"] != "Creep")
    m = client.post("/api/memories", json={"title": "Road trip", "track_ids": [creep["track_id"]]}).json()
    m = client.post(f"/api/memories/{m['memory_id']}/tracks", json={"track_id": weird["track_id"]}).json()
    assert len(m["tracks"]) == 2

    client.put(f"/api/tracks/{creep['track_id']}/love", json={"loved": True})
    d = client.get("/api/dashboard", params={"scope": "love"}).json()
    assert d["overview"]["plays"] == 3
    assert d["ratios"]["memory_coverage_pct"] == 100.0

    detail = client.get(f"/api/tracks/{creep['track_id']}").json()
    assert detail["loved"] == 1 and len(detail["memories"]) == 1

    review = client.get("/api/review").json()
    assert review["channels"][0]["channel"] == "Science Channel"
    assert review["totals"]["channels"] == len(review["channels"]) == client.get("/api/sync").json()["counts"]["non_music"]
    assert client.post("/api/review-channels", json={"channel": "Science Channel", "is_music": False}).json()["updated"] == 1

    sync = client.get("/api/sync").json()
    assert sync["counts"]["non_music"] == 0


def test_pc_is_local_right_after_boot(client, monkeypatch):
    """time.monotonic() counts from boot: a server started in the first minute must still know the PC."""
    from vault.api import app as app_module
    monkeypatch.setattr(app_module, "_own", (float("-inf"), set()))
    monkeypatch.setattr(app_module.time, "monotonic", lambda: 5.0)
    with TestClient(app, client=("127.0.0.1", 50000)) as local:
        assert local.get("/api/dashboard").status_code == 200


def test_review_totals_count_past_the_list(conn):
    """The Review page shows the first 100 channels; its heading counts all of them."""
    from vault import pipeline
    for i in range(105):
        conn.execute("""INSERT INTO staging_raw(staging_id, source_type, source_event_key, payload_json, ingested_at_utc, processing_status)
                        VALUES (?, 'youtube_takeout', ?, ?, '2026-01-01T00:00:00Z', 'non_music_candidate')""",
                     (f"s{i}", f"k{i}", json.dumps({"title": f"Watched v{i}", "subtitles": [{"name": f"Channel {i}"}]})))
    assert len(pipeline.non_music_channels(conn)) == 100
    assert pipeline.review_totals(conn) == {"matches": 0, "channels": 105, "channel_videos": 105}
