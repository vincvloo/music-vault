"""Your playlists, search, artist pages, versions of a song, a year in review, memories without a date."""

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from test_eras import play

from vault import (
    artist_page,
    cache,
    db,
    eras,
    matching,
    moments,
    pipeline,
    saved_playlists,
    search,
    versions,
    year_review,
)
from vault.api.app import app


def song(conn, tid, artist, title, genre="Rock"):
    conn.execute("""INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc, primary_style)
                    VALUES (?, ?, ?, ?, 'x', 'x', ?)""", (tid, artist, title, tid, genre))


def memory(conn, mid, title, kind, songs=()):
    conn.execute("INSERT INTO memories(memory_id, title, kind, created_at_utc, updated_at_utc) VALUES (?, ?, ?, 'x', 'x')", (mid, title, kind))
    conn.executemany("INSERT INTO track_memories(track_id, memory_id) VALUES (?, ?)", [(s, mid) for s in songs])


@pytest.fixture
def vault(conn):
    song(conn, "o1", "Orelsan", "La Quête")
    song(conn, "o2", "Orelsan", "L'odeur de l'essence")
    song(conn, "o3", "OrelSan", "La Quête (Live au Zénith)")
    song(conn, "s1", "Stromae", "L’enfer", "Pop")
    song(conn, "k1", "Kiruua", "La quête (cover)", "Pop")
    conn.execute("INSERT INTO track_artists(track_id, artist, artist_compact) VALUES ('o2', 'Stromae', 'stromae')")
    play(conn, "o1", "2022-03-05", 6)
    play(conn, "o2", "2022-04-05", 2)
    play(conn, "s1", "2022-03-06", 1)
    play(conn, "o1", "2024-05-05", 4)
    play(conn, "o3", "2024-05-06", 1)
    play(conn, "k1", "2024-05-07", 1)
    memory(conn, "norway", "Norvège", "place", ["o1", "o2"])
    memory(conn, "linh", "Linh", "person", ["o1"])
    conn.commit()
    return conn


# ------------------------------------------------------------------ playlists
def ids(conn, pid):
    return [t["track_id"] for t in saved_playlists.one(conn, pid)["tracks"]]


def test_playlist_from_each_source(vault):
    def made(**source):
        return ids(vault, saved_playlists.create(vault, "x", source=source))
    assert made(type="memory", memory_id="norway") == ["o1", "o2"]
    assert made(type="artist", artist="stromae") == ["o2", "s1"]
    assert made(type="list", kind="all", genre="Pop") == ["s1", "k1"] or made(type="list", kind="all", genre="Pop") == ["k1", "s1"]
    assert set(made(type="era", start="2022-03")) >= {"o1", "o2", "s1"}
    with pytest.raises(KeyError):
        made(type="era", start="1999-01")
    with pytest.raises(ValueError, match="no songs"):
        made(type="artist", artist="Nobody")
    with pytest.raises(ValueError, match="name"):
        saved_playlists.create(vault, " ")


def test_change_a_playlist(vault):
    pid = saved_playlists.create(vault, " Road ", ["o1", "gone", "s1", "o1"])
    assert ids(vault, pid) == ["o1", "s1"]
    saved_playlists.add(vault, pid, "o2")
    saved_playlists.add(vault, pid, "o1")                       # already there: it keeps its place
    saved_playlists.reorder(vault, pid, ["o2", "s1", "k1"])     # o1 was added elsewhere meanwhile, k1 isn't in it
    assert ids(vault, pid) == ["o2", "s1", "o1"]
    saved_playlists.remove(vault, pid, "s1")
    saved_playlists.rename(vault, pid, "Trip")
    (p,) = saved_playlists.every(vault, "o2")
    assert (p["title"], p["count"], p["has"]) == ("Trip", 2, True)
    saved_playlists.delete(vault, pid)
    assert saved_playlists.every(vault) == []


def test_a_playlist_survives_merges_and_cleaning(vault):
    song(vault, "empty", "Nobody", "Never played")
    pid = saved_playlists.create(vault, "Mix", ["o3", "s1", "empty"])
    versions.choose(vault, "k1", "o3")
    matching.merge_tracks(vault, "o1", "o3")
    assert ids(vault, pid) == ["o1", "s1", "empty"]
    assert {t["track_id"] for t in versions.of(vault, "o1")["versions"]} == {"o1", "k1"}
    assert "playlist_tracks" in open(pipeline.__file__, encoding="utf-8").read()


# ------------------------------------------------------------------ search
def test_search_everything(vault):
    saved_playlists.create(vault, "Été en Norvège", ["o1"])
    r = search.find(vault, "NORVEGE")
    assert [m["title"] for m in r["memories"]] == ["Norvège"] and [p["title"] for p in r["playlists"]] == ["Été en Norvège"]
    r = search.find(vault, "orel")
    assert r["artists"][0]["artist"] == "Orelsan" and r["artists"][0]["plays"] == 13
    assert [t["track_id"] for t in search.find(vault, "la quete")["tracks"]][0] == "o1"       # the exact title first
    assert [t["track_id"] for t in search.find(vault, "quete kiruua")["tracks"]] == ["k1"]
    assert [t["track_id"] for t in search.find(vault, "essence stromae")["tracks"]] == ["o2"]  # featured artists too
    assert [t["track_id"] for t in search.find(vault, "orelsan")["tracks"]][:2] == ["o1", "o2"]   # an artist's songs, most played first
    eras.rename(vault, "2022-03", "Lycée")
    cache.changed()
    assert [e["title"] for e in search.find(vault, "lycee")["eras"]] == ["Lycée"]
    assert not any(search.find(vault, " ' ").values())


# ------------------------------------------------------------------ artist
def test_artist_story(vault):
    p = artist_page.page(vault, "orelsan", datetime(2026, 1, 1, tzinfo=UTC))
    assert (p["artist"], p["plays"], p["songs"], p["rank"]) == ("Orelsan", 13, 3, 1)
    text = " ".join(p["story"])
    assert "It began in March 2022 with “La Quête”." in text and "Your most played artist of 2022 and 2024." in text
    assert "You were apart for 25 months, until “La Quête” brought you back in May 2024." in text
    assert "You haven't played Orelsan for 20 months." in text
    assert p["peak"] == {"month": "2022-03", "plays": 6, "pct": 86}
    assert p["with"] == [{"artist": "Stromae", "songs": 1}]
    assert [(m["title"], m["songs"]) for m in p["memories"]] == [("Norvège", 2), ("Linh", 1)]
    assert [t["track_id"] for t in p["forgotten"]] == ["o1"]
    for nobody in ("Nobody", "", "???"):
        with pytest.raises(KeyError):
            artist_page.page(vault, nobody)


def test_artist_never_played(vault):
    song(vault, "n", "Newcomer", "Hello")
    vault.commit()
    p = artist_page.page(vault, "Newcomer")
    assert (p["plays"], p["rank"], p["story"], p["months"]) == (0, None, [], [])


# ------------------------------------------------------------------ versions
@pytest.mark.parametrize(("title", "expected"), [
    ("On verra bien (Live)", ("On verra bien", "Live")),
    ("Quand je marche - Live - Seul en scène", ("Quand je marche", "Live")),
    ("à peu près (session acoustique)", ("à peu près", "Acoustic")),
    ("Wake Me Up (slowed + reverb)", ("Wake Me Up", "Slowed or sped up")),
    ("Vois sur ton chemin (Techno Mix)", ("Vois sur ton chemin", "Remix")),
    ("Another Love (Zwette Edit)", ("Another Love", "Edit")),
    ("BABYDOLL (Rock Version)", ("BABYDOLL", "Other version")),
    ("Another You (Another Way)", ("Another You (Another Way)", None)),
    ("Live and Let Die", ("Live and Let Die", None)),
    ("(Live)", ("(Live)", None)),
])
def test_split_version(title, expected):
    assert versions.split(title) == expected


def test_versions_and_your_say(vault):
    v = versions.of(vault, "o3")
    assert [(t["track_id"], t["version"]) for t in v["versions"]] == [("o1", "Original"), ("o3", "Live")]
    assert v["plays"] == 11 and [t["track_id"] for t in v["same_title"]] == ["k1"]      # another artist: only suggested
    assert versions.every(vault)["count"] == 1
    versions.choose(vault, "k1", "o3")
    assert len(versions.of(vault, "o1")["versions"]) == 3 and versions.of(vault, "k1")["chosen"]
    versions.choose(vault, "o3")                                # "not the same song"
    assert versions.of(vault, "o3")["versions"] == []
    versions.choose(vault, "o3", automatic=True)
    versions.choose(vault, "k1", automatic=True)
    assert len(versions.of(vault, "o1")["versions"]) == 2
    with pytest.raises(KeyError):
        versions.choose(vault, "o1", "o1")


# ------------------------------------------------------------------ year
def test_year_in_review(vault):
    vault.execute("UPDATE memories SET month = '2024-05' WHERE memory_id = 'norway'")
    vault.commit()
    y = year_review.review(vault, 2024, date(2024, 6, 1))
    assert (y["plays"], y["songs"], y["so_far"], y["years"]) == (6, 3, True, [2024, 2022])
    assert y["months"][4] == 6 and sum(y["months"]) == 6
    assert y["biggest_day"]["date"] == "2024-05-05" and (y["days"], y["streak"]) == (3, 3)
    assert {t["track_id"] for t in y["finds"]} == {"o3", "k1"}
    assert [a["artist"] for a in y["new_favourites"]] == ["Kiruua"]
    assert [t["track_id"] for t in y["comebacks"]] == ["o1"]
    assert [m["title"] for m in y["memories"]] == ["Norvège"]
    first = year_review.review(vault, 2022, date(2024, 6, 1))
    assert first["finds"] == [] and not first["so_far"]         # everything is new in the first year
    with pytest.raises(KeyError):
        year_review.review(vault, 2023)


def test_year_without_music(conn):
    assert year_review.review(conn) is None


# ------------------------------------------------------------------ dates
def test_memories_without_a_date(vault):
    (m,) = moments.undated(vault)                               # not Linh: people don't need one
    assert m["title"] == "Norvège" and m["guesses"][0] == {"month": "2022-03", "plays": 6}
    moments.settle_date(vault, "norway", "2022-04")
    assert moments.undated(vault) == [] and vault.execute("SELECT month FROM memories WHERE memory_id = 'norway'").fetchone()[0] == "2022-04"
    memory(vault, "p", "Playlist", "other")
    moments.settle_date(vault, "p", None)
    assert moments.undated(vault) == []


def test_api(tmp_path, monkeypatch):
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "vault.db"))
    conn = db.connect()
    song(conn, "a", "AC/DC", "T.N.T.")
    song(conn, "b", "AC/DC", "T.N.T. (Live)")
    for day in range(1, 10):
        play(conn, "a", f"2024-05-0{day}")
        play(conn, "a", f"2024-06-0{day}")
    memory(conn, "m", "Trip", "event", ["a"])
    pipeline.proposals.refresh(conn)
    conn.close()
    cache.changed()
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        assert c.get("/api/year").json()["plays"] == 18
        assert c.get("/api/year?year=1990").status_code == 404
        assert c.get("/api/artists/AC%2FDC").json()["plays"] == 18
        assert c.get("/api/artists/Nobody").status_code == 404
        assert c.get("/api/search?q=ac dc").json()["artists"][0]["artist"] == "AC/DC"
        p = c.post("/api/my-playlists", json={"title": "Loud", "source": {"type": "artist", "artist": "AC/DC"}}).json()
        url = f"/api/my-playlists/{p['playlist_id']}"
        assert [t["track_id"] for t in c.put(f"{url}/tracks/b").json()["tracks"]] == ["a", "b"]
        assert [t["track_id"] for t in c.patch(url, json={"track_ids": ["b", "a"]}).json()["tracks"]] == ["b", "a"]
        assert c.patch(url, json={"title": " "}).status_code == 400
        assert c.get("/api/my-playlists?track_id=b").json()[0]["has"]
        assert len(c.delete(f"{url}/tracks/b").json()["tracks"]) == 1
        c.delete(url)
        assert c.get(url).status_code == 404 and c.put(f"{url}/tracks/a").status_code == 404
        assert c.get("/api/versions").json()["count"] == 1
        c.put("/api/tracks/b/versions", json={})
        assert c.get("/api/versions").json()["count"] == 0      # seen at once
        assert c.get("/api/tracks/zzz/versions").status_code == 404
        assert c.post("/api/undated-memories/m", json={"month": "May"}).status_code == 400
        c.post("/api/undated-memories/m", json={"month": "2024-05"})
        assert c.get("/api/undated-memories").json() == []
        assert len(c.get("/api/proposals").json()) == 1
        c.post("/api/proposals/a", json={"action": "accept"})
        assert c.post("/api/proposals/a", json={"action": "undo"}).status_code == 200
        assert len(c.get("/api/proposals").json()) == 1 and not c.get("/api/tracks/a").json()["loved"]
