"""On this day, people and places, time capsules and the monthly letter."""

import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from test_eras import play, song

from vault import db, looking_back
from vault.api.app import app

TODAY = date(2026, 5, 10)


@pytest.fixture
def vault(conn, monkeypatch):
    monkeypatch.setattr(looking_back, "_today", lambda _: TODAY)
    for tid, artist, genre in (("a", "Alpha", "Rock"), ("b", "Beta", "Pop"), ("c", "Gamma", "Pop")):
        song(conn, tid, artist, genre)
    play(conn, "a", "2024-05-10", 6)
    play(conn, "b", "2025-05-10", 2)
    play(conn, "b", "2026-03-02", 2)
    play(conn, "a", "2026-04-03", 4)
    play(conn, "c", "2026-04-04", 5)
    play(conn, "c", "2026-05-10", 9)            # today: not a past year
    for mid, title, kind, day, month in (("trip", "Norway", "place", None, "2024-05"), ("linh", "Linh", "person", None, None),
                                         ("gig", "Concert", "event", "2025-05-10", "2025-05")):
        conn.execute("""INSERT INTO memories(memory_id, title, kind, memory_date, month, created_at_utc, updated_at_utc)
                        VALUES (?, ?, ?, ?, ?, 'x', 'x')""", (mid, title, kind, day, month))
    conn.executemany("INSERT INTO track_memories(track_id, memory_id) VALUES (?, ?)", [("a", "trip"), ("a", "linh"), ("b", "linh")])
    conn.commit()
    return conn


def test_on_this_day(vault):
    d = looking_back.on_this_day(vault)
    assert [(y["year"], y["years_ago"], y["plays"]) for y in d["years"]] == [(2025, 1, 2), (2024, 2, 6)]
    assert [t["title"] for t in d["years"][1]["first_heard"]] == ["Song a"] and d["years"][0]["first_heard"] == []
    assert [m["title"] for m in d["years"][0]["memories"]] == ["Concert"]
    assert [m["title"] for m in d["month_memories"]] == ["Norway"]
    assert looking_back.on_this_day(vault, date(2024, 2, 29))["years"] == []
    assert looking_back.on_this_day(vault, date(2026, 4, 3))["years"][0]["years_ago"] == 0


def test_people_and_places(vault):
    linh, norway = looking_back.people_and_places(vault)
    assert (linh["title"], linh["songs"], linh["plays"], linh["peak_month"]) == ("Linh", 2, 14, "2024-05")
    assert [w["title"] for w in linh["with"]] == ["Norway"] and [w["title"] for w in norway["with"]] == ["Linh"]


def test_story_suggests_songs_of_that_month(vault):
    play(vault, "c", "2024-05-12", 12)
    s = looking_back.story(vault, "trip")
    assert (s["when"], s["dated"], s["plays"]) == ("2024-05", True, 10)
    assert [t["title"] for t in s["also_then"]] == ["Song c"]
    assert s["months"][0] == {"month": "2024-05", "plays": 6} and s["months"][-1]["month"] == "2026-05"
    with pytest.raises(KeyError):
        looking_back.story(vault, "nope")


def test_capsule_stays_sealed_until_its_day(vault, monkeypatch):
    with pytest.raises(ValueError):
        looking_back.seal(vault, "Too soon", "", TODAY)
    cid = looking_back.seal(vault, "To me", "Secret words", date(2027, 5, 10))
    assert "Secret" not in json.dumps(looking_back.capsules(vault)) and "snapshot" not in looking_back.capsules(vault)[0]
    with pytest.raises(ValueError):
        looking_back.open_capsule(vault, cid)
    monkeypatch.setattr(looking_back, "_today", lambda _: date(2027, 5, 10))
    ready = looking_back.capsules(vault)[0]
    assert ready["state"] == "ready" and "message" not in ready
    vault.execute("DELETE FROM plays WHERE track_id = 'c'")
    vault.execute("DELETE FROM tracks WHERE track_id = 'c'")            # merged or removed since
    opened = looking_back.open_capsule(vault, cid)
    assert opened["message"] == "Secret words"
    assert [(t["title"], t["track_id"]) for t in opened["snapshot"]["tracks"]] == [("Song c", None)]


def test_letter(vault):
    x = looking_back.letter(vault)
    assert x["month"] == "2026-04" and x["months"] == ["2026-04", "2026-03", "2025-05", "2024-05"]
    text = " ".join(x["paragraphs"])
    assert "In April 2026 you pressed play 9 times, on 2 different songs. That's 350 % more than in March." in text
    assert "The one that stuck: “Song c” by Gamma." in text and "“Song a” by Alpha since May 2024" in text
    assert "The songs you link to Linh and Norway were with you again." in text
    assert "This was also the month of Norway." in " ".join(looking_back.letter(vault, "2024-05")["paragraphs"])
    with pytest.raises(KeyError):
        looking_back.letter(vault, "2026-05")                         # not finished


def test_api(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "vault.db"))
    db.connect().close()
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        assert c.get("/api/letter").json() is None and c.get("/api/people-and-places").json() == []
        assert c.get("/api/on-this-day?day=2026-02-28").json()["years"] == []
        assert c.get("/api/letter?month=2020-01").status_code == 404 and c.get("/api/memories/x/story").status_code == 404
        assert c.post("/api/capsules", json={"title": "Old", "opens_on": "2020-01-01"}).status_code == 400
        cid = c.post("/api/capsules", json={"title": "Me", "message": "Hidden", "opens_on": "2999-01-01"}).json()["capsule_id"]
        assert "Hidden" not in c.get("/api/capsules").text and c.post(f"/api/capsules/{cid}/open").status_code == 400
        c.delete(f"/api/capsules/{cid}")
        assert c.get("/api/capsules").json() == []
