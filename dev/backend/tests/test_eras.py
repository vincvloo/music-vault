"""Eras (chapters of your history) and moments worth a memory."""

import pytest
from fastapi.testclient import TestClient

from vault import db, eras, moments
from vault.api.app import app


def song(conn, tid, artist, genre):
    conn.execute("""INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc, primary_style)
                    VALUES (?, ?, ?, ?, 'x', 'x', ?)""", (tid, artist, f"Song {tid}", tid, genre))


def play(conn, tid, day, times=1):
    for i in range(times):
        conn.execute("""INSERT INTO plays(play_id, track_id, played_at_utc, platform, source_type, timestamp_precision)
                        VALUES (?, ?, ?, 'youtube', 'test', 'second')""", (f"{tid}-{day}-{i}", tid, f"{day}T{10 + i // 60:02d}:{i % 60:02d}:00Z"))


@pytest.fixture
def history(conn):
    for g, a in (("Rock", "Stones"), ("Metal", "Anvil"), ("Jazz", "Miles")):
        for i in range(10):
            song(conn, f"{a}{i}", f"{a} {i}", g)
    for m in range(1, 13):                          # half a year of rock, then of metal; a little jazz always
        a = "Stones" if m <= 6 else "Anvil"
        for i in range(10):
            play(conn, f"{a}{i}", f"2024-{m:02d}-{3 + i:02d}", 5)
        play(conn, "Miles0", f"2024-{m:02d}-20", 3)
    conn.commit()
    return conn


def spans(conn):
    return [(e["start"], e["end"]) for e in eras.eras(conn)][::-1]


def test_cut_where_taste_shifts(history):
    assert spans(history) == [("2024-01", "2024-06"), ("2024-07", "2024-12")]
    latest, first = eras.eras(history)
    assert latest["current"] and not first["current"]
    assert first["title"] == "Mostly Rock" and latest["title"] == "Mostly Metal"
    assert latest["genres"][0] == {"genre": "Metal", "pct": 94, "usual_pct": 47}
    assert any("Rock fell from 94 % to 0 %" in s for s in latest["summary"])
    assert not any("new to you" in s for s in first["summary"])      # everything is new at the start


def test_a_name_fixes_the_months(history):
    eras.rename(history, "2024-01", "  Garage   years ")
    eras.rename(history, "2024-07", "Loud")                          # still going on
    history.execute("UPDATE tracks SET primary_style = 'Rock'")      # styles change under it
    for m in range(1, 7):                                            # and time goes on
        for i in range(10):
            play(history, f"Miles{i}", f"2025-{m:02d}-{10 + i}", 5)
    history.execute("UPDATE tracks SET primary_style = 'Jazz' WHERE track_id LIKE 'Miles%'")
    history.commit()
    by_start = {e["start"]: e for e in eras.eras(history)}
    assert (by_start["2024-01"]["end"], by_start["2024-01"]["title"]) == ("2024-06", "Garage years")
    assert (by_start["2024-07"]["end"], by_start["2024-07"]["title"]) == ("2024-12", "Loud")
    assert by_start["2025-01"]["named"] is False
    eras.rename(history, "2024-01", "")
    assert not any(e["title"] == "Garage years" for e in eras.eras(history))
    with pytest.raises(KeyError):
        eras.rename(history, "2019-01", "Nothing here")


def test_empty_and_very_short_histories(conn):
    assert eras.eras(conn) == [] and moments.moments(conn) == {"count": 0, "moments": []}
    song(conn, "a", "A", None)
    play(conn, "a", "2024-05-01")
    assert spans(conn) == [("2024-05", "2024-05")]


def test_moments_are_asked_once_and_date_the_memory(history):
    song(history, "hit", "One Hit", "Pop")
    for d in range(1, 11):
        play(history, "hit", f"2024-03-{d + 10}")
    play(history, "Stones1", "2024-05-25", 60)
    history.execute("INSERT INTO memories(memory_id, title, kind, created_at_utc, updated_at_utc) VALUES ('trip', 'Norway', 'place', 'x', 'x')")
    for tid in ("Anvil0", "Anvil1"):
        history.execute("INSERT INTO track_memories(track_id, memory_id) VALUES (?, 'trip')", (tid,))
    history.commit()
    found = {m["key"]: m for m in moments.moments(history)["moments"]}
    assert found["song:hit"]["plays"] == 10 and found["song:hit"]["month"] == "2024-03"
    assert found["day:2024-05-25"]["plays"] == 60
    assert found["when:trip"]["title"] == "Norway"

    mid = moments.answer(history, "song:hit", title="Exams", kind="event")
    assert tuple(history.execute("SELECT title, month FROM memories WHERE memory_id = ?", (mid,)).fetchone()) == ("Exams", "2024-03")
    moments.answer(history, "day:2024-05-25", skip=True)
    with pytest.raises(ValueError):
        moments.answer(history, "when:trip")
    moments.answer(history, "when:trip", month="2024-08")
    assert not {"song:hit", "day:2024-05-25", "when:trip"} & {m["key"] for m in moments.moments(history)["moments"]}
    with pytest.raises(KeyError):
        moments.answer(history, "song:hit", title="Again")
    where = {m["title"]: (e["start"], e["end"]) for e in eras.eras(history) for m in e["memories"]}
    assert where["Exams"][0] <= "2024-03" <= where["Exams"][1] and where["Norway"][0] <= "2024-08" <= where["Norway"][1]


def test_api(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "vault.db"))
    db.connect().close()
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        assert c.get("/api/eras").json() == [] and c.get("/api/moments").json()["count"] == 0
        assert c.put("/api/eras/2024-01", json={"title": "X"}).status_code == 404
        assert c.post("/api/moments", json={"key": "song:x", "title": "X"}).status_code == 404
        assert c.post("/api/memories", json={"title": "Trip", "month": "2024-13"}).status_code == 400
        m = c.post("/api/memories", json={"title": "Trip", "month": "2024-03"}).json()
        assert m["month"] == "2024-03"
