import json

from fastapi.testclient import TestClient

from vault import db, metrics, pipeline
from vault.api.app import app


def history(tmp_path, name, vid, time, channel="Band - Topic", header="YouTube Music"):
    f = tmp_path / name
    f.write_text(json.dumps([{"header": header, "title": f"Watched Song {vid}",
                              "titleUrl": f"https://music.youtube.com/watch?v={vid}",
                              "subtitles": [{"name": channel}], "time": time}]), encoding="utf-8")
    return f


def test_plays_keep_their_account(conn, tmp_path):
    pipeline.import_path(conn, history(tmp_path, "a.json", "aaaaaaaaaaa", "2026-01-01T10:00:00Z"))
    pipeline.import_path(conn, history(tmp_path, "b.json", "bbbbbbbbbbb", "2019-01-01T10:00:00Z"), account=" Old  Google ")
    accounts = dict(conn.execute("SELECT account, COUNT(*) FROM plays GROUP BY account").fetchall())
    assert accounts == {"Main": 1, "Old Google": 1}
    o = metrics.overview(conn, metrics.Filters(accounts=("Old Google",)))
    assert o["plays"] == 1


def test_play_created_later_keeps_import_account(conn, tmp_path):
    # Set aside as non-music, approved later in Review: still belongs to the account it came from.
    pipeline.import_path(conn, history(tmp_path, "b.json", "ccccccccccc", "2019-01-01T10:00:00Z",
                                       channel="Some Vlogger", header="YouTube"), account="Old Google")
    assert pipeline.decide_channel(conn, "Some Vlogger", True) == 1
    assert conn.execute("SELECT account FROM plays").fetchone()[0] == "Old Google"


def test_accounts_api(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "acc.db"))
    c = TestClient(app, client=("127.0.0.1", 50000))
    f = history(tmp_path, "watch-history.json", "aaaaaaaaaaa", "2026-01-01T10:00:00Z")
    with open(f, "rb") as fh:
        r = c.post("/api/imports", files={"file": ("watch-history.json", fh)}, data={"account": "Second"})
    assert r.status_code == 200 and r.json()[0]["account"] == "Second"
    assert [a["account"] for a in c.get("/api/accounts").json()] == ["Second"]
    assert c.get("/api/dashboard", params={"account": "Nope"}).json()["overview"]["plays"] == 0
    assert c.put("/api/accounts", json={"name": "Second", "new_name": "Work"}).json()[0]["account"] == "Work"
    conn = db.connect()
    assert conn.execute("SELECT account FROM sync_runs WHERE source_type <> 'excel_legacy'").fetchone()[0] == "Work"
