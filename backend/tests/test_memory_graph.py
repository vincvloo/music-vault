import pytest
from fastapi.testclient import TestClient

from vault import db, memory_graph
from vault.api.app import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "graph.db"))
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        yield c


def track(conn, n):
    from vault.matching import Matcher, TrackInput
    from vault.normalize import clean
    return Matcher(conn).match(TrackInput(clean("Artist", f"Song {n}"))).track_id


def memory(c, title, kind="other", tracks=()):
    return c.post("/api/memories", json={"title": title, "kind": kind, "track_ids": list(tracks)}).json()["memory_id"]


def test_part_of_rolls_songs_up(client):
    conn = db.connect()
    s = [track(conn, i) for i in range(6)]
    conn.commit()
    norway = memory(client, "Norway", "place", s[0:2])
    lofoten = memory(client, "Lofoten", "place", s[1:4])     # s[1] in both
    reine = memory(client, "Reine", "place", [s[4]])
    tereza = memory(client, "Tereza", "person", [s[2], s[5]])

    assert client.post(f"/api/memories/{lofoten}/parents", json={"parent_id": norway}).status_code == 200
    assert client.post(f"/api/memories/{reine}/parents", json={"parent_id": lofoten}).status_code == 200
    d = client.get(f"/api/memories/{norway}").json()
    assert len(d["tracks"]) == 2
    assert {t["via"] for t in d["inherited_tracks"]} == {"Lofoten", "Reine"} and len(d["inherited_tracks"]) == 3
    assert [c["title"] for c in d["children"]] == ["Lofoten"]
    lst = {m["title"]: m for m in client.get("/api/memories").json()}
    assert lst["Norway"]["tracks_total"] == 5 and lst["Reine"]["parents"][0]["title"] == "Lofoten"

    # Loops and people are refused
    r = client.post(f"/api/memories/{norway}/parents", json={"parent_id": reine})
    assert r.status_code == 400 and "loop" in r.json()["detail"]
    assert client.post(f"/api/memories/{tereza}/parents", json={"parent_id": norway}).status_code == 400
    assert client.patch(f"/api/memories/{lofoten}", json={"kind": "person"}).status_code == 400

    # A person's places come from shared songs
    rel = client.get(f"/api/memories/{tereza}").json()["related"]
    assert {r["title"] for r in rel} == {"Lofoten", "Norway"}


def test_suggestions(client):
    conn = db.connect()
    s = [track(conn, i) for i in range(5)]
    conn.commit()
    norway = memory(client, "Norway", "place", s)
    lofoten = memory(client, "Lofoten", "other", s[:2])
    memory(client, "Linh", "person", s[:3])
    sug = client.get("/api/memory-suggestions").json()
    assert [(x["child"], x["parent"]) for x in sug] == [("Lofoten", "Norway")]   # never a person
    after = client.post("/api/memory-suggestions",
                        json={"parent_id": norway, "child_id": lofoten, "action": "accept"}).json()
    assert after == []
    assert memory_graph.descendants(conn, norway) == {lofoten}


def test_reverse_and_ignore(client):
    conn = db.connect()
    s = [track(conn, i) for i in range(4)]
    conn.commit()
    vancouver = memory(client, "Vancouver", "place", s)
    canada = memory(client, "Canada", "place", s[:2])
    [sug] = client.get("/api/memory-suggestions").json()
    assert (sug["child"], sug["parent"]) == ("Canada", "Vancouver")
    client.post("/api/memory-suggestions", json={"parent_id": vancouver, "child_id": canada, "action": "reverse"})
    assert memory_graph.descendants(conn, canada) == {vancouver}
    assert client.get("/api/memory-suggestions").json() == []
