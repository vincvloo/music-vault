"""Featured artists and collaborations: who a track is by, and who gets the play in stats."""

import json

from vault import credits, db, metrics, pipeline


def yt(vid, time, title, channel):
    return {"header": "YouTube", "title": f"Watched {title}", "time": time,
            "titleUrl": f"https://www.youtube.com/watch?v={vid}", "subtitles": [{"name": channel}]}


def ytm(vid, time, title, channel):
    return {**yt(vid, time, title, channel), "header": "YouTube Music",
            "titleUrl": f"https://music.youtube.com/watch?v={vid}"}


def load(conn, tmp_path, entries, name="w.json"):
    f = tmp_path / name
    f.write_text(json.dumps(entries), encoding="utf-8")
    pipeline.import_path(conn, f)


def tracks(conn):
    return {r["title"]: (r["artist"], json.loads(r["f"])) for r in conn.execute(
        "SELECT t.title, t.artist, (SELECT json_group_array(artist) FROM track_artists a WHERE a.track_id = t.track_id) f "
        "FROM tracks t")}


def test_featured_in_titles_and_names():
    assert credits.featured_in("Song (feat. Stromae & Angèle)") == ["Stromae", "Angèle"]
    assert credits.featured_in("Song [ft. A, B]") == ["A", "B"]
    assert credits.featured_in("Orelsan feat. Thomas Bangalter") == ["Thomas Bangalter"]
    assert credits.featured_in("Song (with @ElectricCallboy)") == ["ElectricCallboy"]
    assert credits.featured_in("Feather") == []
    assert credits.featured_in("Spaceman (feat. FiNCHOFFiCiAL)") == ["FiNCH"]
    assert credits.featured_in("Enemy feat. J.I.D (from the series Arcane)") == ["J.I.D"]
    assert credits.featured_in("Song ft. A - Remix") == ["A"]
    assert credits.compact("OrelSan") == credits.compact("Orelsan")
    assert credits.compact("@ElectricCallboy") == credits.compact("Electric Callboy")


def test_collaboration_is_merged_into_the_same_song(conn, tmp_path):
    load(conn, tmp_path, [
        ytm("aaaaaaaaaaa", "2026-01-01T10:00:00Z", "RATATATA", "BABYMETAL - Topic"),
        ytm("ccccccccccc", "2026-01-01T09:00:00Z", "Tekkno Train", "Electric Callboy - Topic"),
        yt("bbbbbbbbbbb", "2026-01-02T10:00:00Z", "BABYMETAL x @ElectricCallboy - RATATATA (OFFICIAL VIDEO)", "BABYMETAL"),
    ])
    t = tracks(conn)
    assert t["RATATATA"] == ("BABYMETAL", ["Electric Callboy"])
    assert len(t) == 2
    assert conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0] == 3
    # The next time the collaboration title comes in, it lands on the same song
    load(conn, tmp_path, [yt("bbbbbbbbbbb", "2026-02-02T10:00:00Z", "BABYMETAL x @ElectricCallboy - RATATATA (OFFICIAL VIDEO)",
                             "BABYMETAL")], name="w2.json")
    assert len(tracks(conn)) == 2


def test_bands_with_and_are_not_split(conn, tmp_path):
    load(conn, tmp_path, [ytm(f"bigflo{i:05d}", f"2026-01-0{i + 1}T10:00:00Z", f"Song {i}", "Bigflo & Oli - Topic")
                          for i in range(3)] + [ytm("oliii000001", "2026-01-05T10:00:00Z", "Solo", "Oli - Topic")])
    assert {a for a, _ in tracks(conn).values()} == {"Bigflo & Oli", "Oli"}


def test_stats_credit_every_artist_and_group_spellings(conn, tmp_path):
    load(conn, tmp_path, [
        ytm("aaaaaaaaaaa", "2026-01-01T10:00:00Z", "Jour meilleur", "Orelsan - Topic"),
        ytm("bbbbbbbbbbb", "2026-01-01T11:00:00Z", "La Quête", "OrelSan - Topic"),
        ytm("ccccccccccc", "2026-01-01T12:00:00Z", "Paradis (feat. Stromae)", "OrelSan - Topic"),
    ])
    top = {a["artist"]: a["plays"] for a in metrics.overview(conn, metrics.Filters())["top_artists"]}
    assert top == {"OrelSan": 3, "Stromae": 1} or top == {"Orelsan": 3, "Stromae": 1}
    years = metrics.year_by_year(conn, metrics.Filters())
    assert years[0]["artists"] == 2 and years[0]["new_artists"] == 2


def test_listenbrainz_artist_list_and_backfill(conn, tmp_path):
    from vault import listenbrainz_sync
    listen = {"listened_at": 1797703200, "recording_msid": "m1",
              "track_metadata": {"artist_name": "M83, Bruit ≤", "track_name": "Radar, Far, Gone - Bruit ≤ Remix",
                                 "additional_info": {"artist_names": ["M83", "Bruit ≤"], "music_service": "spotify.com",
                                                     "spotify_id": "https://open.spotify.com/track/3IxdRJoPIIk4PRDHz8siko"}}}
    db.set_setting(conn, listenbrainz_sync.K_USER, "me")
    from vault.parsers import listenbrainz
    pipeline.import_plays(conn, list(listenbrainz.parse_listens([listen])), "listenbrainz")
    assert tracks(conn)["Radar, Far, Gone - Bruit ≤ Remix"] == ("M83", ["Bruit ≤"])
    conn.execute("DELETE FROM track_artists")
    assert credits.backfill(conn, pipeline._reparse) == 1


def test_tricky_names():
    class Cat(credits._Catalog):
        def __init__(self, known):
            from collections import Counter, defaultdict
            self.tracks = Counter({credits.compact(k): 1 for k in known})
            self.display = defaultdict(Counter, {credits.compact(k): Counter({k: 1}) for k in known})
            self.mb_bands = {credits.compact("Earth, Wind & Fire")}
    cat = Cat(["Stromae", "Orelsan", "Lil Nas X"])
    split = credits.split_collaboration
    assert split("Stromae, Pomme", cat) == ("Stromae", ["Pomme"])
    assert split("RAF Camora x Ufo361", cat) == ("RAF Camora", ["Ufo361"])       # 'x': always a collaboration
    assert split("Luv Resval & Alkpote", cat) is None                             # maybe a duo
    assert split("Leslie Odom, Jr.", cat) is None
    assert split("Earth, Wind & Fire", cat) is None                               # MusicBrainz knows the band
    assert split("Inpatient (Ren x Chris Webby)", cat) == ("Inpatient", [])
    assert split("Sleeping With Sirens", cat) is None
    assert split("Lil Nas X X Michael Jackson", cat) == ("Lil Nas X", ["Michael Jackson"])
    assert split("Canoe (Official Lyric Video)", cat) is None
    assert split("AREA21 (@MartinGarrix & @Maejor)", cat) == ("AREA21", [])
