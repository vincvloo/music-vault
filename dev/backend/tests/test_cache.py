"""Results kept in memory: worked out once, and never out of date after a change."""

import threading
import time

import pytest
from fastapi.testclient import TestClient
from test_eras import play, song

from vault import cache, db, eras
from vault.api.app import app


@pytest.fixture
def path(tmp_path, monkeypatch):
    file = tmp_path / "vault.db"
    monkeypatch.setenv("VAULT_DB", str(file))
    conn = db.connect()
    song(conn, "a", "Alpha", "Rock")
    play(conn, "a", "2024-05-01", 9)
    conn.commit()
    conn.close()
    cache.changed()
    return file


def test_together_it_is_worked_out_once(path):
    done, got = [], []

    def work():
        done.append(1)
        time.sleep(0.05)
        return {"x": 1}

    def ask():
        conn = db.connect()
        got.append(cache.cached(conn, ("x",), work))
        conn.close()

    threads = [threading.Thread(target=ask) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(done) == 1 and got == [{"x": 1}] * 8


def test_what_makes_it_work_again(path, monkeypatch):
    done = []

    def ask():
        conn = db.connect()
        cache.cached(conn, ("x",), lambda: done.append(1))
        conn.close()
        return len(done)

    assert (ask(), ask()) == (1, 1)
    conn = db.connect()
    play(conn, "a", "2024-05-02")
    assert cache.cached(conn, ("x",), lambda: "own changes") == "own changes"
    conn.commit()
    conn.close()
    assert (ask(), ask()) == (2, 2)                       # a play arrived
    cache.changed()
    assert (ask(), ask()) == (3, 3)                       # you changed something
    now = time.monotonic()
    monkeypatch.setattr(cache.time, "monotonic", lambda: now + cache.KEEP_SECONDS + 1)
    assert ask() == 4                                     # styles found meanwhile


def test_kept_through_changes(path):
    def ask(value):
        conn = db.connect()
        got = cache.cached(conn, ("x",), lambda: value, through_changes=True)
        conn.close()
        return got

    assert ask("old") == "old"
    cache.changed()
    assert ask("new") == "old"
    conn = db.connect()
    play(conn, "a", "2024-05-03")
    conn.commit()
    conn.close()
    assert ask("new") == "new"


def test_a_change_during_the_work_is_not_lost(path):
    conn = db.connect()
    cache.cached(conn, ("x",), lambda: cache.changed() or "old")
    assert cache.cached(conn, ("x",), lambda: "new") == "new"
    conn.close()


def test_pages_show_your_changes_at_once(path, monkeypatch):
    counted = []
    read = eras._read
    monkeypatch.setattr(eras, "_read", lambda conn: counted.append(1) or read(conn))
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        for page in ("board", "eras", "moments", "letter", "people-and-places", "on-this-day", "board"):
            assert c.get(f"/api/{page}").status_code == 200
        assert len(counted) == 1
        assert c.get("/api/people-and-places").json() == []
        c.post("/api/memories", json={"title": "Linh", "kind": "person", "track_ids": ["a"]})
        assert [m["title"] for m in c.get("/api/people-and-places").json()] == ["Linh"]
