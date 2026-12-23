"""Backups: made, thinned, copied without secrets, and restored."""

import gzip
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from vault import backup, db, enrich
from vault.api.app import app


@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "data" / "vault.db"))
    monkeypatch.setattr(backup, "_errors", {"backup": None, "copy": None})
    c = db.connect()
    add(c, "t1")
    db.set_setting(c, "gemini_api_key", "test-key-one")
    yield c
    c.close()


def add(c, tid):
    c.execute("""INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc)
                 VALUES (?, 'A', ?, ?, 'x', 'x')""", (tid, tid, tid))
    c.commit()


def tracks(c):
    return [r[0] for r in c.execute("SELECT track_id FROM tracks ORDER BY 1")]


def test_restore_brings_content_back_and_keeps_current_keys(vault):
    made = backup.create()
    add(vault, "t2")
    vault.execute("DELETE FROM tracks WHERE track_id = 't1'")
    vault.commit()
    db.set_setting(vault, "gemini_api_key", "test-key-two")
    safety = backup.restore(made.name)
    assert tracks(vault) == ["t1"]                                  # seen by a connection already open
    assert db.get_setting(vault, "gemini_api_key") == "test-key-two"
    assert vault.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    backup.restore(safety.name)                                     # and the restore can be undone
    assert tracks(vault) == ["t2"]
    assert not [p for p in backup.folder().iterdir() if not backup.NAME.fullmatch(p.name)]


def test_damaged_newer_or_busy_changes_nothing(vault, monkeypatch):
    made = backup.create()
    data = made.read_bytes()
    made.write_bytes(data[: len(data) // 2])
    with pytest.raises(backup.BackupError):
        backup.restore(made.name)
    with pytest.raises(backup.BackupError):
        backup.restore("../vault.db")
    made.write_bytes(data)
    monkeypatch.setattr(db, "latest_version", lambda: 1)
    with pytest.raises(backup.BackupError, match="newer version"):
        backup.restore(made.name)
    monkeypatch.undo()


def test_busy_refused(vault, monkeypatch):
    made = backup.create()
    monkeypatch.setattr(enrich._job, "running", True)
    with pytest.raises(backup.BackupError, match="MusicBrainz"):
        backup.restore(made.name)


def test_second_folder_has_no_secrets(vault, tmp_path):
    second = tmp_path / "usb"
    second.mkdir()
    made = backup.create()
    backup.set_copy_folder(vault, f'"{second}"')
    raw = gzip.decompress((second / made.name).read_bytes())
    assert b"test-key-one" not in raw and b"test-key-one" in gzip.decompress(made.read_bytes())
    made.unlink()                                                   # the first disk is lost
    assert backup.status(vault)["backups"][0]["here"] is False
    add(vault, "t2")
    backup.restore(made.name)
    assert tracks(vault) == ["t1"] and db.get_setting(vault, "gemini_api_key") == "test-key-one"
    (second / made.name).unlink()
    second.rmdir()                                                  # unplugged
    backup.tick()
    st = backup.status(vault)
    assert "Couldn't copy" in st["errors"][0] and st["backups"]     # the main one is still made
    with pytest.raises(backup.BackupError):
        backup.set_copy_folder(vault, "relative")


def test_daily_and_thinning(vault):
    backup.tick()
    backup.tick()
    assert len(backup.files(backup.folder())) == 1 and not backup.due()
    now = datetime.now(UTC)
    for d in range(1, 400):
        (backup.folder() / f"vault-{now - timedelta(days=d):%Y%m%dT%H%M%SZ}-auto.db.gz").touch()
    mine = backup.folder() / "vault-20200101T000000Z-manual.db.gz"
    mine.touch()
    backup._thin(backup.folder())
    left = backup.files(backup.folder())
    assert mine in left
    ages = [(now - backup._taken(p)).days for p in left if p != mine]
    assert len([a for a in ages if a < 7]) == 7 and 17 <= len(ages) <= 23 and max(ages) > 300


def test_backed_up_before_an_upgrade(tmp_path):
    path = tmp_path / "old.db"
    with closing(sqlite3.connect(path)) as c:
        for number, sql in db._migrations()[:-1]:
            c.executescript("BEGIN;" + sql + f";PRAGMA user_version={number};COMMIT;")
    db.connect(path).close()
    db.connect(path).close()
    assert [backup._kind(p) for p in backup.files(tmp_path / "backups")] == ["upgrade"]


def test_api(vault):
    with TestClient(app, client=("127.0.0.1", 50000)) as pc:
        made = pc.post("/api/backups").json()["backups"][0]
        assert made["kind"] == "manual" and made["bytes"] > 0
        assert pc.post("/api/backups/restore", json={"name": made["name"]}).status_code == 200
        assert pc.post("/api/backups/restore", json={"name": "nope"}).status_code == 409
        assert pc.put("/api/backups/folder", json={"folder": "Z:/not/there"}).status_code == 400
        phone = {"X-Forwarded-For": "192.168.1.42"}
        assert pc.post("/api/backups/restore", json={"name": made["name"]}, headers=phone).status_code == 401
