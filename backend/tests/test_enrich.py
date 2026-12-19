"""Artist styles and countries from MusicBrainz, with a fake MusicBrainz (no network)."""

import json

import httpx

from vault import db, enrich, styles
from vault.matching import Matcher, TrackInput
from vault.normalize import clean


def fake_musicbrainz(artists: dict[str, list[dict]], recordings: dict[str, list[str]] | None = None,
                     busy_first: int = 0, songs: dict[str, list[dict]] | None = None):
    calls = {"n": 0, "busy": busy_first}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["busy"]:
            calls["busy"] -= 1
            return httpx.Response(503, headers={"retry-after": "0"})
        q = request.url.params["query"]
        if request.url.path.endswith("/artist"):
            name = q.split('"')[1]
            return httpx.Response(200, json={"artists": artists.get(name, [])})
        title = q.split('"')[1]
        if songs and title in songs:
            return httpx.Response(200, json={"recordings": songs[title]})
        ids = (recordings or {}).get(title, [])
        return httpx.Response(200, json={"recordings": [
            {"artist-credit": [{"artist": {"id": i}} for i in ids]}]})

    mb = enrich.MusicBrainz(httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda s: None)
    return mb, calls


def artist(id_, name, country=None, tags=(), aliases=()):
    return {"id": id_, "name": name, "country": country, "type": "Group",
            "tags": [{"name": t, "count": c} for t, c in tags], "aliases": [{"name": a} for a in aliases]}


def add_track(conn, artist_name, title, plays=1):
    m = Matcher(conn)
    tid = m.match(TrackInput(clean(artist_name, title))).track_id
    for i in range(plays):
        conn.execute("INSERT INTO plays(play_id, track_id, played_at_utc, platform, source_type, account) "
                     "VALUES (?, ?, ?, 'youtube', 'test', 'Main')", (f"{tid}-{i}", tid, f"2024-01-01T00:00:{i:02d}Z"))
    conn.commit()
    return tid


def test_style_mapping():
    assert styles.style_of("Symphonic rock") == "Rock"
    assert styles.style_of("pop punk") == "Punk"
    assert styles.style_of("dubstep") == "Electronic"
    assert styles.style_of("Hip-hop français") == "Hip-hop"
    assert styles.style_of("british") is None
    main, detail = styles.summarize([("alternative rock", 43), ("british", 14), ("electronic", 14)])
    assert main == "Rock" and detail == ["Alternative rock", "Electronic"]


def test_lookup_sets_style_and_country(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    creep = add_track(conn, "Radiohead", "Creep", plays=5)
    add_track(conn, "Unknown Band", "Song")
    mb, _ = fake_musicbrainz({"Radiohead": [
        artist("rh", "Radiohead", "GB", [("alternative rock", 43), ("electronic", 14)]),
        artist("other", "Radiohead Tribute", "US")]})
    p = enrich.run(conn, mb=mb)
    assert (p.found, p.not_found, p.done, p.total) == (1, 1, 2, 2)
    t = conn.execute("SELECT primary_style, secondary_styles_json, style_source, country FROM tracks "
                     "WHERE track_id = ?", (creep,)).fetchone()
    assert (t["primary_style"], t["style_source"], t["country"]) == ("Rock", "musicbrainz", "GB")
    assert json.loads(t["secondary_styles_json"]) == ["Alternative rock", "Electronic"]
    # A second run has nothing left to do (unknown artists are retried only on request).
    assert enrich.artists_to_look_up(conn) == []
    assert len(enrich.artists_to_look_up(conn, retry_not_found=True)) == 1


def test_same_name_resolved_with_a_recording(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    add_track(conn, "Ren", "Hi Ren")
    mb, _ = fake_musicbrainz({"Ren": [artist("ren-uk", "Ren", "GB", [("hip hop", 3)]),
                                      artist("ren-jp", "REN", "JP", [("pop", 2)])]},
                             recordings={"Hi Ren": ["ren-uk"]})
    enrich.run(conn, mb=mb)
    row = conn.execute("SELECT status, mbid FROM artist_info").fetchone()
    assert tuple(row) == ("found", "ren-uk")


def test_unsure_and_collaboration_and_retry_when_busy(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    add_track(conn, "Twin", "A", plays=3)
    add_track(conn, "Orelsan & Stromae", "La pluie", plays=2)
    mb, calls = fake_musicbrainz({
        "Twin": [artist("t1", "Twin"), artist("t2", "Twin")],                       # can't tell them apart
        "Orelsan": [artist("o", "Orelsan", "FR", [("hip hop", 5)], aliases=["OrelSan"])],
    }, busy_first=2)
    p = enrich.run(conn, mb=mb)
    assert (p.found, p.ambiguous, p.errors) == (1, 1, 0)
    status = dict(conn.execute("SELECT name, status FROM artist_info").fetchall())
    assert status == {"Twin": "ambiguous", "Orelsan & Stromae": "found"}
    assert calls["n"] > 2       # the two "busy" answers were retried


def test_your_styles_win_and_songs_can_have_their_own(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    a = add_track(conn, "Radiohead", "Creep")
    b = add_track(conn, "Radiohead", "Nude")
    conn.execute("INSERT INTO artist_tags(artist_key, source, tag, weight) VALUES ('radiohead', 'excel', 'Art pop', 1)")
    conn.commit()
    mb, _ = fake_musicbrainz({"Radiohead": [artist("rh", "Radiohead", "GB", [("alternative rock", 43)])]})
    enrich.run(conn, mb=mb)

    def song(tid):
        r = conn.execute("SELECT secondary_styles_json, genres_json, primary_style, style_source FROM tracks "
                         "WHERE track_id = ?", (tid,)).fetchone()
        return json.loads(r[0]), json.loads(r[1]), r[2], r[3]

    # The sheet wins over MusicBrainz.
    assert song(b) == (["Art pop"], ["Pop"], "Pop", "excel")
    # Your artist styles win over the sheet, for every song of the artist.
    styles.set_artist_styles(conn, "Radiohead", ["Art rock", "Electronic", "art rock"])
    styles.apply(conn, artist_key="radiohead")
    assert song(b) == (["Art rock", "Electronic"], ["Rock", "Electronic"], "Rock", "artist")
    # One song can have its own styles; clearing them gives it the artist's again.
    styles.set_track_styles(conn, a, ["Grunge", "Post-grunge"])
    styles.apply(conn, track_id=a)
    assert song(a) == (["Grunge", "Post-grunge"], ["Rock"], "Rock", "manual")
    assert song(b)[3] == "artist"
    styles.set_track_styles(conn, a, [])
    styles.apply(conn, track_id=a)
    assert song(a)[3] == "artist"
    # Back to automatic: the sheet again.
    styles.set_artist_styles(conn, "Radiohead", [])
    styles.apply(conn)
    assert song(b)[3] == "excel"


def test_move_a_style_to_another_genre(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    a = add_track(conn, "Bo Burnham", "Content")
    conn.execute("INSERT INTO artist_tags(artist_key, source, tag, weight) VALUES "
                 "('bo_burnham', 'excel', 'Comedy', 1), ('bo_burnham', 'excel', 'Comedy rock', 0.5)")
    styles.apply(conn)
    def genres():
        return json.loads(conn.execute("SELECT genres_json FROM tracks WHERE track_id = ?", (a,)).fetchone()[0])
    assert genres() == ["Rock", "Other"]         # "Other" never comes first when a real genre exists
    styles.set_genre(conn, "comedy", "Humour")   # your own genre name
    styles.apply(conn)
    assert genres() == ["Humour", "Rock"]
    cat = {r["style"]: r for r in styles.catalog(conn)}
    assert cat["Comedy"]["genre"] == "Humour" and cat["Comedy"]["moved"] and cat["Comedy rock"]["genre"] == "Rock"
    styles.set_genre(conn, "Comedy", None)
    styles.apply(conn)
    assert genres() == ["Rock", "Other"]


def test_musicbrainz_noise_tags_are_not_styles():
    picked = styles.pick_styles([("hip hop", 10), ("french", 9), ("france", 8), ("pop rap", 3), ("trap", 1)],
                                "musicbrainz")
    assert picked == ["Hip hop", "Pop rap"]       # nationalities dropped; "trap" has too few votes


def test_styles_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vault.api.app import app
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "v.db"))
    conn = db.connect(tmp_path / "v.db")
    a = add_track(conn, "Radiohead", "Creep")
    add_track(conn, "Radiohead", "Nude")
    c = TestClient(app, client=("127.0.0.1", 50000))

    assert c.put("/api/artists/styles", json={"artist": "Radiohead", "styles": ["Art rock", "Electronic"]}).json()["tracks"] == 2
    d = c.put(f"/api/tracks/{a}/styles", json={"styles": ["Grunge"]}).json()
    assert d["styles"] == [{"style": "Grunge", "genre": "Rock"}] and d["own_styles"] is True
    assert [s["style"] for s in d["artist_styles"]["styles"]] == ["Art rock", "Electronic"]
    assert d["artist_styles"]["source"] == "manual" and d["artist_styles"]["automatic"] == []

    listed = c.get("/api/styles").json()
    assert listed["tracks_by_genre"] == {"Rock": 2, "Electronic": 1}
    assert {s["style"] for s in listed["styles"]} == {"Grunge", "Art rock", "Electronic"}
    assert [t["title"] for t in c.get("/api/tracks", params={"genre": "Electronic"}).json()] == ["Nude"]
    assert [t["title"] for t in c.get("/api/tracks", params={"style": "grunge"}).json()] == ["Creep"]

    moved = c.put("/api/styles/genre", json={"style": "Electronic", "genre": "Rock"}).json()
    assert moved["tracks_by_genre"] == {"Rock": 2}


def recording(title, artist_id, tags, date=None):
    return {"id": f"rec-{title}", "title": title, "artist-credit": [{"name": "x", "artist": {"id": artist_id}}],
            "tags": [{"name": t, "count": c} for t, c in tags], "first-release-date": date}


def test_songs_with_a_different_style_are_proposed(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    papa = add_track(conn, "Stromae", "Papaoutai", plays=6)
    alors = add_track(conn, "Stromae", "Alors on danse", plays=5)
    rare = add_track(conn, "Stromae", "Rare song", plays=1)          # not important enough to check
    mb, _ = fake_musicbrainz(
        {"Stromae": [artist("st", "Stromae", "BE", [("hip hop", 5), ("chanson", 4)])]},
        songs={"Papaoutai": [recording("Papaoutai", "st", [("electro house", 4), ("dance-pop", 3)], "2013-05-17"),
                             recording("Papaoutai", "st", [], "2014"),
                             recording("Papaoutai", "someone-else", [("metal", 9)])],     # other artist: ignored
               "Alors on danse": [recording("Alors on danse", "st", [("hip hop", 3), ("folk metal", 1)], "2009")]})
    conn.execute("UPDATE tracks SET release_year = 2010 WHERE track_id = ?", (alors,))   # e.g. from your sheet
    p = enrich.run(conn, mb=mb)
    assert (p.songs_total, p.songs_found, p.suggested) == (2, 2, 1)
    checked = dict(conn.execute("SELECT track_id, status FROM track_style_check").fetchall())
    assert checked == {papa: "found", alors: "found"} and rare not in checked
    years = dict(conn.execute("SELECT track_id, release_year FROM tracks").fetchall())
    assert (years[papa], years[alors], p.years) == (2013, 2010, 1)   # earliest release; a known year stays

    [s] = enrich.pending_suggestions(conn)
    assert s["track_id"] == papa
    assert s["styles"] == [{"style": "Electro house", "genre": "Electronic"}, {"style": "Dance-pop", "genre": "Pop"}]
    assert [x["style"] for x in s["artist_styles"]] == ["Hip hop", "Chanson"]

    enrich.decide(conn, papa, accept=True)
    row = conn.execute("SELECT secondary_styles_json, style_source FROM tracks WHERE track_id = ?", (papa,)).fetchone()
    assert json.loads(row[0]) == ["Electro house", "Dance-pop"] and row[1] == "manual"
    assert enrich.pending_suggestions(conn) == []
    assert enrich.songs_to_check(conn) == []


def test_ignored_proposal_is_not_made_again(tmp_path):
    conn = db.connect(tmp_path / "v.db")
    papa = add_track(conn, "Stromae", "Papaoutai", plays=6)
    conn.execute("INSERT INTO artist_tags(artist_key, source, tag, weight) VALUES ('stromae', 'excel', 'Hip hop', 1)")
    tags = [["electro house", 4]]
    assert enrich.suggest(conn, papa, "Stromae", tags) == ["Electro house"]
    enrich.decide(conn, papa, accept=False)
    assert enrich.suggest(conn, papa, "Stromae", tags) is None
    assert conn.execute("SELECT status FROM track_style_suggestions").fetchone()[0] == "dismissed"


def test_style_suggestions_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vault.api.app import app
    monkeypatch.setenv("VAULT_DB", str(tmp_path / "v.db"))
    conn = db.connect(tmp_path / "v.db")
    papa = add_track(conn, "Stromae", "Papaoutai", plays=6)
    conn.execute("INSERT INTO artist_tags(artist_key, source, tag, weight) VALUES ('stromae', 'excel', 'Hip hop', 1)")
    enrich.suggest(conn, papa, "Stromae", [["electro house", 4]])
    conn.commit()
    c = TestClient(app, client=("127.0.0.1", 50000))
    [s] = c.get("/api/style-suggestions").json()
    assert s["title"] == "Papaoutai" and s["styles"][0]["genre"] == "Electronic"
    assert c.get(f"/api/tracks/{papa}").json()["style_proposal"] == [{"style": "Electro house", "genre": "Electronic"}]
    assert c.post(f"/api/style-suggestions/{papa}", json={"accept": True}).status_code == 200
    d = c.get(f"/api/tracks/{papa}").json()
    assert d["style_proposal"] is None and d["genres"] == ["Electronic"]
    assert c.post("/api/style-suggestions/nope", json={"accept": True}).status_code == 404
    assert c.get("/api/enrich").json()["suggestions_pending"] == 0
