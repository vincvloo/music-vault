"""The Update button: who may press it, and what it reports."""

import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from vault import db, update
from vault.api.app import app


@pytest.fixture
def installed(tmp_path, monkeypatch):
    dev, home = tmp_path / "dev", tmp_path / "app"
    for d in (dev / "scripts", dev / "backend/src", home / "program", home / "data"):
        d.mkdir(parents=True)
    (dev / "scripts/update-app.ps1").touch()
    (dev / "backend/src/x.py").touch()
    (home / "program/installed.json").write_text(json.dumps({"dev": str(dev), "at": int(time.time()) - 60}))
    monkeypatch.setattr(update, "app_folder", lambda: home)
    monkeypatch.setattr(update, "_process", None)
    monkeypatch.setenv("VAULT_DESKTOP", "1")
    monkeypatch.setenv("VAULT_DB", str(home / "data/vault.db"))
    db.connect().close()
    return home


class Process:
    code = None

    def poll(self):
        return self.code


def test_status(installed):
    s = update.status()
    assert s["can_update"] and s["available"] and not s["running"] and s["state"] == "idle"
    info = installed / "program/installed.json"
    info.write_text(json.dumps({**json.loads(info.read_text()), "at": int(time.time()) + 60}))
    assert not update.status()["available"]
    file = installed / "data/update.json"
    file.write_text('{"state": "installing", "message": ""}')
    assert update.status()["running"]
    os.utime(file, (0, 0))                                      # the PC was switched off meanwhile
    assert update.status()["state"] == "failed"
    info.unlink()
    assert not update.status()["can_update"]


def test_start_once_with_a_clean_environment_and_close_when_asked(installed, monkeypatch):
    started, closed, process = [], [], Process()
    monkeypatch.setattr(update.subprocess, "Popen", lambda args, **k: started.append((args, k)) or process)
    monkeypatch.setattr(update, "on_close", lambda: closed.append(1))
    update.start()
    update.start()                                              # a second press changes nothing
    assert len(started) == 1 and "-Restart" in started[0][0]
    assert not {"VAULT_DB", "VAULT_DESKTOP"} & set(started[0][1]["env"])
    assert not closed
    (installed / "data/update.json").write_text('{"state": "closing", "message": ""}')
    for _ in range(40):
        if closed:
            break
        time.sleep(0.1)
    assert closed
    process.code = 1
    assert update.status()["state"] == "failed"


def test_only_from_the_pc_and_not_from_another_site(installed, monkeypatch):
    pressed = []
    monkeypatch.setattr(update, "start", lambda: pressed.append(1))
    with TestClient(app, client=("127.0.0.1", 50000), base_url="http://localhost") as c:
        assert c.get("/api/update").json()["can_update"]
        assert c.post("/api/update", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        assert c.post("/api/update", headers={"X-Forwarded-For": "192.168.1.50"}).status_code in (401, 403)
        assert not pressed
        assert c.post("/api/update", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200 and pressed
        monkeypatch.delenv("VAULT_DESKTOP")
        assert c.get("/api/update").json() == {"can_update": False} and c.post("/api/update").status_code == 400
