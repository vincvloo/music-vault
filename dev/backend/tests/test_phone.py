"""The phone: PIN chosen on the PC, its addresses, and who counts as the PC."""

import pytest
from fastapi.testclient import TestClient

from vault import db, desktop, phone
from vault.api import app as app_module
from vault.api.app import app

PHONE = {"X-Forwarded-For": "100.64.0.7"}      # through Tailscale, which runs on the PC


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "vault.db"))
    monkeypatch.setattr(app_module, "_failed_logins", {})
    monkeypatch.setattr(phone, "_tailscale", lambda *a: None)
    db.connect().close()
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        yield c


def test_pin_is_chosen_on_the_pc(pc):
    assert pc.put("/api/auth/pin", json={"pin": "12ab56"}).status_code == 400
    assert pc.put("/api/auth/pin", json={"pin": "482915"}, headers=PHONE).status_code == 403
    assert pc.post("/api/auth/login", json={"pin": "482915"}, headers=PHONE).status_code == 403   # none yet
    assert pc.put("/api/auth/pin", json={"pin": "482915"}).status_code == 200
    assert pc.get("/api/phone", headers=PHONE).status_code == 401
    assert pc.post("/api/auth/login", json={"pin": "482915"}, headers=PHONE).status_code == 200
    assert pc.get("/api/board", headers=PHONE).status_code == 200
    assert pc.get("/api/phone", headers=PHONE).status_code == 403                                 # signed in, but not the PC
    pc.put("/api/auth/pin", json={"pin": "591826"})
    assert pc.get("/api/board", headers=PHONE).status_code == 401                                 # changing it signs out


def test_wrong_pins_lock_only_that_device(pc):
    pc.put("/api/auth/pin", json={"pin": "482915"})
    for _ in range(5):
        assert pc.post("/api/auth/login", json={"pin": "000000"}, headers=PHONE).status_code == 401
    assert pc.post("/api/auth/login", json={"pin": "482915"}, headers=PHONE).status_code == 429
    other = {"X-Forwarded-For": "100.64.0.8"}
    assert pc.post("/api/auth/login", json={"pin": "482915"}, headers=other).status_code == 200


def test_another_site_pointing_here_is_not_the_pc(pc):
    assert pc.get("/api/board", headers={"Host": "evil.example.com"}).status_code == 401
    assert pc.get("/api/board", headers={"Host": "localhost:8765"}).status_code == 200


def test_addresses(monkeypatch):
    monkeypatch.setattr(phone, "wifi_address", lambda: "192.168.1.20")
    monkeypatch.setattr(phone, "_tailscale", lambda *a: None)
    s = phone.status(8765, True)
    assert s["qr_url"] == "http://192.168.1.20:8765" and s["qr"].startswith("<svg") and s["tailscale"]["state"] == "missing"
    answers = {"status": {"BackendState": "Running", "Self": {"DNSName": "pc.tail1.ts.net."}}, "serve": {}}
    monkeypatch.setattr(phone, "_tailscale", lambda *a: answers[a[0]])
    assert phone.tailscale(8765)["state"] == "ready"
    answers["serve"] = {"Web": {"pc.tail1.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8765"}}}}}
    assert phone.status(8765, True)["qr_url"] == "https://pc.tail1.ts.net"
    assert phone.tailscale(8766)["state"] == "ready"        # another port isn't the vault
    answers["status"] = {"BackendState": "Stopped"}
    assert phone.tailscale(8765)["state"] == "off"


def test_start_with_windows_is_for_the_installed_app(pc, tmp_path, monkeypatch):
    monkeypatch.delenv("VAULT_DESKTOP", raising=False)
    assert pc.get("/api/desktop").json() == {"app": False, "start_with_windows": False}
    assert pc.put("/api/desktop", json={"start_with_windows": True}).status_code == 400
    link = tmp_path / "Music Vault.lnk"
    monkeypatch.setenv("VAULT_DESKTOP", "1")
    monkeypatch.setattr(desktop, "startup_link", lambda: link)
    monkeypatch.setattr(desktop.subprocess, "run", lambda *a, **k: link.touch())
    assert pc.put("/api/desktop", json={"start_with_windows": True}).json()["start_with_windows"] is True
    assert pc.put("/api/desktop", json={"start_with_windows": True}, headers=PHONE).status_code in (401, 403)
    assert pc.put("/api/desktop", json={"start_with_windows": False}).json()["start_with_windows"] is False
