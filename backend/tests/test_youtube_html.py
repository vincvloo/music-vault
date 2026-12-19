import zipfile
from pathlib import Path

from vault import pipeline
from vault.parsers.youtube_html import parse_date

FIX = Path(__file__).parent / "fixtures"


def test_parse_date():
    assert parse_date("18 déc. 2026, 12:56:39 CET") == "2026-12-18T11:56:39Z"
    assert parse_date("2 août 2025, 21:05:00 CEST") == "2025-08-02T19:05:00Z"
    assert parse_date("Dec 1, 2026, 9:15:00 PM CET") == "2026-12-01T20:15:00Z"
    assert parse_date("Dec 1, 2026, 12:05:00 AM UTC") == "2026-12-01T00:05:00Z"
    assert parse_date("nonsense") is None


def test_html_import(conn):
    [(_, r)] = pipeline.import_path(conn, FIX / "watch-history.html")
    assert r.records_in == 3                # removed video + ad skipped
    assert r.plays_added == 1               # Creep (YT Music)
    assert r.non_music == 2                 # Ren + Science Channel: regular channels, sorted in Review
    plats = dict(conn.execute("SELECT platform, COUNT(*) FROM plays GROUP BY platform").fetchall())
    assert plats.get("youtube_music") == 1  # header with a non-breaking space still recognised


def test_html_and_json_share_keys(conn):
    pipeline.import_path(conn, FIX / "watch-history.html")
    before = conn.execute("SELECT COUNT(*) FROM staging_raw").fetchone()[0]
    [(_, r)] = pipeline.import_path(conn, FIX / "watch-history.html")
    assert r.already_imported == 3
    assert conn.execute("SELECT COUNT(*) FROM staging_raw").fetchone()[0] == before


def test_html_inside_takeout_zip(conn, tmp_path):
    z = tmp_path / "takeout.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.write(FIX / "watch-history.html", "Takeout/YouTube et YouTube Music/historique/watch-history.html")
        f.writestr("Takeout/YouTube et YouTube Music/historique/Historique des recherches.html",
                   "<html>searches</html>")
    [(name, r)] = pipeline.import_path(conn, z)
    assert name.endswith("watch-history.html") and r.records_in == 3


def test_artist_channel_recognised(conn, tmp_path):
    import json
    entries = [
        # newest first, like Takeout: the official-channel video comes before the artist is known
        {"header": "YouTube", "title": "Watched OrelSan - Jour meilleur [CLIP OFFICIEL]",
         "titleUrl": "https://www.youtube.com/watch?v=jm1", "subtitles": [{"name": "orelsan"}],
         "time": "2026-12-02T10:00:00Z"},
        {"header": "YouTube Music", "title": "Watched Jour meilleur",
         "titleUrl": "https://music.youtube.com/watch?v=jm2", "subtitles": [{"name": "OrelSan - Topic"}],
         "time": "2026-12-01T10:00:00Z"},
        {"header": "YouTube", "title": "Watched Le journal de 13h",
         "titleUrl": "https://www.youtube.com/watch?v=news", "subtitles": [{"name": "France Inter"}],
         "time": "2026-12-01T13:00:00Z"},
    ]
    f = tmp_path / "watch-history.json"
    f.write_text(json.dumps(entries), encoding="utf-8")
    [(_, r)] = pipeline.import_path(conn, f)
    assert r.plays_added == 2 and r.non_music == 1
    # "[CLIP OFFICIEL]" removed -> both plays on the same track
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 1
