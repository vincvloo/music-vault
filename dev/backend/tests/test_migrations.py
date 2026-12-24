"""Upgrading the database: once, even when many pages open it at the same time."""

import sqlite3
import threading
from contextlib import closing

import pytest

from vault import backup, db


def old_database(path, version):
    with closing(sqlite3.connect(path)) as c:
        c.execute("PRAGMA journal_mode=WAL")          # as every vault that has been opened
        for number, sql in db._migrations():
            if number <= version:
                c.executescript(sql + f";PRAGMA user_version={number};")


def test_many_connections_upgrade_once(tmp_path, monkeypatch):
    file = tmp_path / "vault.db"
    old_database(file, 16)
    made, errors = [], []
    monkeypatch.setattr(backup, "create", lambda *a: made.append(a))
    start = threading.Barrier(12)

    def open_it():
        start.wait()
        try:
            db.connect(file).close()
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=open_it) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == [] and len(made) == 1
    with closing(sqlite3.connect(file)) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.latest_version()


def test_a_failed_step_leaves_no_trace(tmp_path, monkeypatch):
    file = tmp_path / "vault.db"
    db.connect(file).close()
    n = db.latest_version() + 1
    monkeypatch.setattr(db, "_migrations", lambda: [(n, "CREATE TABLE half (a);\nCREATE TABLE half (a);\n")])
    monkeypatch.setattr(backup, "create", lambda *a: None)
    with pytest.raises(sqlite3.OperationalError):
        db.connect(file)
    with closing(sqlite3.connect(file)) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == n - 1
        assert not c.execute("SELECT 1 FROM sqlite_master WHERE name = 'half'").fetchone()
