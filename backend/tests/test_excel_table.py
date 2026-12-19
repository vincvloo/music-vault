"""The 'table' Excel layout: separate Artist / Song columns plus song info (fake data)."""

import datetime as dt
import json

from openpyxl import Workbook

from vault import pipeline

HEADERS = ["Artistes", "Chanson", "Album ", "Année ", "Style artiste (wiki)", "Lien Youtube",
           "Souvenir (lieux, personnes)", "Playlist", "Language", "Origin", "Licence", "Chords"]
ROWS = [
    ["Radiohead ", "Creep", "Pablo Honey", 1993, "Alternative rock; art rock",
     "https://www.youtube.com/watch?v=XFkzRNyygfk", "Norway, Lofoten", "Chill", "English", "British", None,
     "The 4 chords"],
    ["Radiohead", "Karma Police", None, None, None, None, "norvège, Alex", "chill, 5am", None, None, None,
     "the 4 chords"],
    ["Some Band", 505, None, 2308, None, "https://open.spotify.com/track/0123456789abcdefghijkl",
     "Arcane LoL", "Friend", "Japonese", None, None, None],
    ["Grandson", dt.time(6, 0), None, None, None, " ", None, "Eurovision, Party", "NC", None, None, None],
]


def make_sheet(path, rows=ROWS):
    wb = Workbook()
    ws = wb.active
    ws.title = "Music"
    ws.append(HEADERS)
    for r in rows:
        ws.append(r)
    for _ in range(8):
        ws.append([None] * 12)
    ws.append([9, 0, 3, 4])            # stats block under the list: must be ignored
    wb.create_sheet("Album").append(["Album", "Artist"])
    wb.save(path)
    return path


def tags(conn, kind):
    return {(r[0], r[1]) for r in conn.execute(
        "SELECT t.title, g.value FROM track_tags g JOIN tracks t USING (track_id) WHERE kind = ?", (kind,))}


def test_table_layout(conn, tmp_path):
    # Creep was watched on YouTube before: the sheet's link must land on that same track.
    yt = [{"header": "YouTube Music", "title": "Watched Creep (Remastered)",
           "titleUrl": "https://music.youtube.com/watch?v=XFkzRNyygfk",
           "subtitles": [{"name": "Radiohead - Topic"}], "time": "2024-01-01T10:00:00Z"}]
    (tmp_path / "watch-history.json").write_text(json.dumps(yt), encoding="utf-8")
    pipeline.import_path(conn, tmp_path / "watch-history.json")

    [(_, r)] = pipeline.import_path(conn, make_sheet(tmp_path / "base.xlsx"))
    assert r.records_in == 4 and r.loved == 4 and r.review == 0
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 4
    creep = conn.execute("SELECT * FROM tracks WHERE youtube_video_id = 'XFkzRNyygfk'").fetchone()
    assert creep["album"] == "Pablo Honey" and creep["release_year"] == 1993
    assert conn.execute("SELECT COUNT(*) FROM plays WHERE track_id = ?", (creep["track_id"],)).fetchone()[0] == 1

    titles = {r[0] for r in conn.execute("SELECT title FROM tracks")}
    assert {"505", "6:00"} <= titles
    assert conn.execute("SELECT release_year FROM tracks WHERE title = '505'").fetchone()[0] is None  # 2308
    assert conn.execute("SELECT spotify_uri FROM tracks WHERE title = '505'").fetchone()[0] \
        == "spotify:track:0123456789abcdefghijkl"

    # Style is per artist: Karma Police gets Radiohead's style although its row has none.
    style = dict(conn.execute("SELECT title, primary_style FROM tracks").fetchall())
    # ...mapped to the short list of main styles; the sheet's own words are kept as detail.
    assert style["Karma Police"] == "Rock"

    mems = {r[0]: r[1] for r in conn.execute(
        "SELECT m.title, COUNT(*) FROM memories m JOIN track_memories USING (memory_id) GROUP BY m.title")}
    assert mems == {"Norway": 2, "Lofoten": 1, "Alex": 1, "Arcane": 1, "LoL": 1, "Friend": 1, "Eurovision": 1}

    assert tags(conn, "language") == {("Creep", "English"), ("505", "Japanese")}       # NC dropped
    assert tags(conn, "playlist") == {("Creep", "Chill"), ("Karma Police", "Chill"),
                                      ("Karma Police", "5AM"), ("6:00", "Party")}
    assert tags(conn, "chords") == {("Creep", "The 4 chords"), ("Karma Police", "The 4 chords")}


def test_reimport_updates_info_but_keeps_unlove(conn, tmp_path):
    path = make_sheet(tmp_path / "base.xlsx")
    pipeline.import_path(conn, path)
    tid = conn.execute("SELECT track_id FROM tracks WHERE title = 'Karma Police'").fetchone()[0]
    conn.execute("UPDATE track_love SET is_loved = 0 WHERE track_id = ?", (tid,))

    rows = [list(r) for r in ROWS]
    rows[1][6] = "Norway, Bergen"                       # a souvenir added later in Excel
    [(_, r)] = pipeline.import_path(conn, make_sheet(tmp_path / "base2.xlsx", rows))
    assert r.already_imported == 4 and r.loved == 0
    assert conn.execute("SELECT is_loved FROM track_love WHERE track_id = ?", (tid,)).fetchone()[0] == 0
    linked = {r[0] for r in conn.execute(
        "SELECT m.title FROM memories m JOIN track_memories tm USING (memory_id) WHERE tm.track_id = ?", (tid,))}
    assert "Bergen" in linked
    assert conn.execute("SELECT COUNT(*) FROM memories WHERE title = 'Norway'").fetchone()[0] == 1


def test_api_tags_and_filter(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from vault import db
    from vault.api.app import app

    monkeypatch.setenv("VAULT_DB", str(tmp_path / "api.db"))
    conn = db.connect()
    pipeline.import_path(conn, make_sheet(tmp_path / "base.xlsx"))
    c = TestClient(app, client=("127.0.0.1", 50000))
    tags = c.get("/api/tags").json()
    assert {"kind": "playlist", "value": "Chill", "tracks": 2} in tags
    titles = {t["title"] for t in c.get("/api/tracks", params={"tag": "playlist:Chill"}).json()}
    assert titles == {"Creep", "Karma Police"}
    tid = conn.execute("SELECT track_id FROM tracks WHERE title = 'Creep'").fetchone()[0]
    d = c.get(f"/api/tracks/{tid}").json()
    assert d["tags"]["language"] == ["English"] and [x["style"] for x in d["styles"]] == ["Alternative rock", "Art rock"] and d["genres"] == ["Rock"]
