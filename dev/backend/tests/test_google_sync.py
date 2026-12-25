"""Google Data Portability sync with a fake Google (no network)."""

import io
import json
import urllib.parse
import zipfile

import httpx
import pytest

from vault import db, google_sync, pipeline

CLIENT_JSON = json.dumps({"installed": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "s3cret"}})


def activity(minutes_ago_iso: str, vid: str, title: str, channel: str, header="YouTube Music"):
    return {"header": header, "title": f"Watched {title}", "titleUrl": f"https://www.youtube.com/watch?v={vid}",
            "subtitles": [{"name": channel}], "time": minutes_ago_iso, "products": ["YouTube"]}


def archive(entries) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Portability/My Activity/YouTube/MyActivity.json", json.dumps(entries))
    return buf.getvalue()


class FakeGoogle:
    def __init__(self, entries, states=("IN_PROGRESS", "COMPLETE"), token_error=None, initiate_status=200):
        self.entries, self.states, self.token_error, self.initiate_status = entries, list(states), token_error, initiate_status
        self.reset_status: int | None = 200
        self.initiated: list[dict] = []
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.calls.append(request.url.path)
        if url.startswith(google_sync.TOKEN_URL):
            form = dict(urllib.parse.parse_qsl(request.content.decode()))
            if self.token_error:
                return httpx.Response(400, json={"error": self.token_error})
            if form["grant_type"] == "authorization_code":
                assert form["code_verifier"] and form["client_secret"] == "s3cret"
                return httpx.Response(200, json={"access_token": "at", "refresh_token": "rt",
                                                 "refresh_token_expires_in": 7 * 86400})
            return httpx.Response(200, json={"access_token": "at2"})
        if url.endswith("portabilityArchive:initiate"):
            assert request.headers["authorization"].startswith("Bearer ")
            self.initiated.append(json.loads(request.content))
            if self.initiate_status != 200:
                return httpx.Response(self.initiate_status, json={"error": {"message": "Too many exports"}})
            return httpx.Response(200, json={"archiveJobId": "job1", "accessType": "ACCESS_TYPE_TIME_BASED"})
        if url.endswith("/archiveJobs/job1/portabilityArchiveState"):
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            return httpx.Response(200, json={"state": state, "urls": ["https://storage.example/a.zip"] if state == "COMPLETE" else []})
        if url == "https://storage.example/a.zip":
            return httpx.Response(200, content=archive(self.entries))
        if url.endswith("authorization:reset"):
            if self.reset_status is None:
                raise httpx.ConnectError("offline")
            return httpx.Response(self.reset_status, json={} if self.reset_status == 200 else {"error": {"message": "Busy"}})
        return httpx.Response(404)


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "v.db"))
    return db.connect()


def connect(conn, fake):
    client = httpx.Client(transport=httpx.MockTransport(fake))
    google_sync.set_client(conn, CLIENT_JSON)
    url = google_sync.auth_url(conn, "http://localhost:8765/api/google/callback")
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert q["scope"] == google_sync.SCOPE and q["access_type"] == "offline" and q["code_challenge_method"] == "S256"
    google_sync.finish_auth(conn, "code", q["state"], "http://localhost:8765/api/google/callback", client)
    return client


def test_client_must_look_right(conn):
    with pytest.raises(google_sync.GoogleError):
        google_sync.set_client(conn, "not a client")
    google_sync.set_client(conn, "123-abc.apps.googleusercontent.com")
    assert google_sync.status(conn)["client_set"]


def test_sign_in_rejects_a_foreign_state(conn):
    google_sync.set_client(conn, CLIENT_JSON)
    google_sync.auth_url(conn, "http://localhost:8765/api/google/callback")
    with pytest.raises(google_sync.GoogleError):
        google_sync.finish_auth(conn, "code", "forged", "http://localhost:8765/api/google/callback")


def test_full_sync_imports_new_plays(conn):
    fake = FakeGoogle([activity("2026-12-19T10:00:00Z", "vid000000a1", "Song A", "Band - Topic"),
                       activity("2026-12-19T10:05:00Z", "vid000000b2", "Song B", "Band - Topic")])
    client = connect(conn, fake)
    st = google_sync.status(conn)
    assert st["connected"] and st["consent_days_left"] in (6, 7)
    db.set_setting(conn, google_sync.K_ACCOUNT, "Main")

    reports = google_sync.sync(conn, client, sleep=lambda s: None)
    assert sum(r.plays_added for r in reports) == 2
    rows = conn.execute("SELECT source_type, account FROM plays").fetchall()
    assert {tuple(r) for r in rows} == {("youtube_portability", "Main")}
    assert fake.initiated == [{"resources": ["myactivity.youtube"]}]       # first time: everything
    st = google_sync.status(conn)
    assert st["last_success_at"] and st["last_error"] is None and not st["export_pending"]
    assert not google_sync.due(conn)                                       # 24 h window

    # Next day: only from a little before the newest play, and nothing is counted twice.
    conn.execute("UPDATE sync_sources SET next_allowed_at_utc = '2000-01-01T00:00:00Z'")
    fake.states = ["COMPLETE"]
    reports = google_sync.sync(conn, client, sleep=lambda s: None)
    assert fake.initiated[1]["startTime"] == "2026-12-17T10:05:00Z"
    assert sum(r.plays_added for r in reports) == 0
    assert conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 2


def test_takeout_and_api_dont_double_count(conn, tmp_path):
    e = activity("2026-12-19T10:00:00Z", "vid000000a1", "Song A", "Band - Topic")
    (tmp_path / "watch-history.json").write_text(json.dumps([e]), encoding="utf-8")
    pipeline.import_path(conn, tmp_path / "watch-history.json")
    client = connect(conn, FakeGoogle([e], states=["COMPLETE"]))
    google_sync.sync(conn, client, sleep=lambda s: None)
    assert conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 1


def test_refused_export_is_retried_later_not_in_a_loop(conn):
    client = connect(conn, FakeGoogle([], initiate_status=429))
    with pytest.raises(google_sync.GoogleError, match="Too many exports"):
        google_sync.sync(conn, client, sleep=lambda s: None)
    st = google_sync.status(conn)
    assert "Too many exports" in st["last_error"] and not google_sync.due(conn)


def test_expired_consent_asks_to_reconnect(conn):
    fake = FakeGoogle([])
    client = connect(conn, fake)
    fake.token_error = "invalid_grant"
    with pytest.raises(google_sync.GoogleError, match="reconnect"):
        google_sync.sync(conn, client, sleep=lambda s: None)
    st = google_sync.status(conn)
    assert not st["connected"] and "reconnect" in st["last_error"] and not google_sync.due(conn)


def test_pending_export_resumes_after_restart(conn):
    fake = FakeGoogle([activity("2026-12-19T10:00:00Z", "vid000000a1", "Song A", "Band - Topic")],
                      states=["IN_PROGRESS"])
    client = connect(conn, fake)
    google_sync.POLL_MAX, old = google_sync.timedelta(seconds=-1), google_sync.POLL_MAX
    try:
        with pytest.raises(google_sync.GoogleError, match="very long"):
            google_sync.sync(conn, client, sleep=lambda s: None)
    finally:
        google_sync.POLL_MAX = old
    assert google_sync.status(conn)["export_pending"] and len(fake.initiated) == 1
    fake.states = ["COMPLETE"]
    google_sync.sync(conn, client, sleep=lambda s: None)
    assert len(fake.initiated) == 1                                   # the same export, not a new one
    assert conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 1


def test_disconnect(conn):
    fake = FakeGoogle([])
    client = connect(conn, fake)
    google_sync.disconnect(conn, client)
    assert not google_sync.status(conn)["connected"] and fake.calls[-1].endswith("authorization:reset")


def test_reconnect_gives_the_old_access_back_first(conn):
    fake = FakeGoogle([])
    google_sync.release(conn, httpx.Client(transport=httpx.MockTransport(fake)))
    assert not fake.calls                                              # first connection: nothing to give back
    client = connect(conn, fake)
    google_sync.release(conn, client)
    st = google_sync.status(conn)
    assert fake.calls[-1].endswith("authorization:reset") and not st["connected"] and st["consent_expires_at"] is None
    connect(conn, fake)
    assert google_sync.status(conn)["connected"]


@pytest.mark.parametrize("answer", [500, None])
def test_reconnect_stays_connected_if_google_doesnt_confirm(conn, answer):
    fake = FakeGoogle([])
    client = connect(conn, fake)
    fake.reset_status = answer
    with pytest.raises(google_sync.GoogleError, match="still connected"):
        google_sync.release(conn, client)
    assert google_sync.status(conn)["connected"]


def test_reconnect_when_the_access_already_ended(conn):
    fake = FakeGoogle([])
    client = connect(conn, fake)
    fake.token_error = "invalid_grant"
    google_sync.release(conn, client)
    assert not google_sync.status(conn)["connected"]


def test_reconnect_waits_for_a_running_sync(conn, monkeypatch):
    client = connect(conn, FakeGoogle([]))
    monkeypatch.setattr(google_sync, "_job", google_sync.Job(running=True))
    with pytest.raises(google_sync.GoogleError, match="running"):
        google_sync.release(conn, client)
    assert google_sync.status(conn)["connected"]


def test_reconnect_from_the_app(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vault.api.app import app
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "v.db"))
    c = TestClient(app, base_url="http://localhost:8765", client=("127.0.0.1", 50000))
    conn = db.connect()
    fake = FakeGoogle([])
    client = connect(conn, fake)
    monkeypatch.setattr(google_sync.httpx, "Client", lambda **_: client)
    r = c.post("/api/google/connect")
    assert r.status_code == 200 and r.json()["url"].startswith(google_sync.AUTH_URL)
    assert fake.calls[-1].endswith("authorization:reset")


def test_renaming_the_account_moves_the_sync_with_it(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vault.api.app import app
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "v.db"))
    c = TestClient(app, client=("127.0.0.1", 50000))
    assert c.get("/api/google").json()["account"] == "Main"
    c.put("/api/accounts", json={"name": "Main", "new_name": "Vincent"})
    assert c.get("/api/google").json()["account"] == "Vincent"
    c.put("/api/accounts", json={"name": "Other", "new_name": "Elsewhere"})
    assert c.get("/api/google").json()["account"] == "Vincent"
