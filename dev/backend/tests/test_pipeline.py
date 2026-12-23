from pathlib import Path

from openpyxl import Workbook

from vault import metrics, pipeline, proposals

FIX = Path(__file__).parent / "fixtures"


def count(conn, sql):
    return conn.execute(sql).fetchone()[0]


def test_youtube_import(conn):
    [(_, r)] = pipeline.import_path(conn, FIX / "watch-history.json")
    assert r.records_in == 5          # removed video + ad skipped by the parser
    assert r.plays_added == 4         # 2x Creep (YTM), Weird Fishes (VEVO), Creep by uploader (catalog match)
    assert r.non_music == 1           # the airplane video
    plats = dict(conn.execute("SELECT platform, COUNT(*) FROM plays GROUP BY platform").fetchall())
    assert plats == {"youtube_music": 2, "youtube": 2}
    titles = {t for (t,) in conn.execute("SELECT title FROM tracks")}
    assert titles == {"Creep", "Weird Fishes/Arpeggi"}
    yt = conn.execute("SELECT is_complete, ms_played FROM plays LIMIT 1").fetchone()
    assert yt["is_complete"] is None and yt["ms_played"] is None


def test_reimport_is_idempotent(conn):
    pipeline.import_path(conn, FIX / "watch-history.json")
    before = (count(conn, "SELECT COUNT(*) FROM plays"), count(conn, "SELECT COUNT(*) FROM staging_raw"))
    [(_, r)] = pipeline.import_path(conn, FIX / "watch-history.json")
    after = (count(conn, "SELECT COUNT(*) FROM plays"), count(conn, "SELECT COUNT(*) FROM staging_raw"))
    assert before == after
    assert r.already_imported == 5 and r.plays_added == 0


def test_spotify_extended(conn):
    [(_, r)] = pipeline.import_path(conn, FIX / "Streaming_History_Audio_2024.json")
    assert r.plays_added == 2  # podcast skipped
    creep = conn.execute(
        "SELECT p.* FROM plays p JOIN tracks t USING (track_id) WHERE t.title = 'Creep'").fetchone()
    assert creep["played_at_utc"] == "2024-03-05T08:00:00Z"   # ts - ms_played
    assert creep["device_type"] == "mobile" and creep["is_complete"] == 1
    karma = conn.execute(
        "SELECT p.* FROM plays p JOIN tracks t USING (track_id) WHERE t.title = 'Karma Police'").fetchone()
    assert karma["is_complete"] == 0 and karma["skipped"] == 1


def test_spotify_and_youtube_share_tracks(conn):
    pipeline.import_path(conn, FIX / "watch-history.json")
    pipeline.import_path(conn, FIX / "Streaming_History_Audio_2024.json")
    assert count(conn, "SELECT COUNT(*) FROM tracks WHERE title = 'Creep'") == 1


def test_non_music_channel_approve(conn):
    pipeline.import_path(conn, FIX / "watch-history.json")
    chans = pipeline.non_music_channels(conn)
    assert chans[0]["channel"] == "Science Channel"
    pipeline.decide_channel(conn, "Science Channel", is_music=True)
    assert count(conn, "SELECT COUNT(*) FROM plays") == 5
    assert count(conn, "SELECT COUNT(*) FROM staging_raw WHERE processing_status='non_music_candidate'") == 0


def _excel(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.append(["My loved songs"])
    ws.append(["Song/ artist", "Number of appearances", "Diff Years"])
    ws.append(["Radiohead - Creep", 5, 4])
    ws.append(["Karma Police by Radiohead", 2, 1])
    ws.append(["Just a title without artist", 1, 0])
    ws.append([None, None, None])
    p = tmp_path / "legacy.xlsx"
    wb.save(p)
    return p


def test_excel_import(conn, tmp_path):
    pipeline.import_path(conn, FIX / "watch-history.json")
    [(_, r)] = pipeline.import_path(conn, _excel(tmp_path))
    assert r.records_in == 3 and r.loved == 2 and r.review == 1
    love = conn.execute(
        "SELECT l.* FROM track_love l JOIN tracks t USING (track_id) WHERE t.title = 'Creep'").fetchone()
    assert love["legacy_appearance_count"] == 5 and love["legacy_diff_years"] == 4
    assert love["source_of_love"] == "excel_import"
    assert count(conn, "SELECT COUNT(*) FROM plays WHERE source_type = 'excel_legacy'") == 0
    # Fix the unsplittable row from the review queue
    item = next(i for i in pipeline.review_items(conn) if i["source_type"] == "excel_legacy")
    pipeline.resolve_review(conn, item["staging_id"], "fix", "Some Artist", "Just a title")
    assert count(conn, "SELECT COUNT(*) FROM track_love") == 3


def test_gap_detection(conn, tmp_path):
    pipeline.import_path(conn, FIX / "watch-history.json")
    later = tmp_path / "watch-history-later.json"
    later.write_text(
        '[{"header": "YouTube Music", "title": "Watched Creep", '
        '"titleUrl": "https://music.youtube.com/watch?v=XFkzRNyygfk", '
        '"subtitles": [{"name": "Radiohead - Topic"}], "time": "2025-01-01T10:00:00Z"}]',
        encoding="utf-8")
    [(_, r)] = pipeline.import_path(conn, later)
    assert r.gap_detected


def test_proposals_and_metrics(conn):
    from vault import db
    from vault.matching import Matcher, TrackInput
    from vault.normalize import clean

    tid = Matcher(conn).match(TrackInput(clean("Gym", "Loop"))).track_id
    for i in range(8):
        month = 1 + i % 2
        conn.execute(
            "INSERT INTO plays(play_id, track_id, platform, source_type, played_at_utc, ms_played, is_complete) "
            "VALUES (?, ?, 'spotify', 'spotify_extended', ?, 200000, 1)",
            (db.new_id(), tid, f"2024-0{month}-{10 + i:02d}T18:00:00Z"))
    conn.commit()
    assert proposals.refresh(conn) == 1
    proposals.decide(conn, tid, "stats_only")
    assert proposals.refresh(conn) == 0
    d = metrics.dashboard(conn, metrics.Filters())
    assert d["overview"]["plays"] == 8
    assert sum(map(sum, d["heatmap"])) == 8
    assert d["sessions"]["count"] == 8
    assert metrics.dashboard(conn, metrics.Filters(scope="love"))["overview"]["plays"] == 0


def test_nothing_to_import_lists_each_file(conn, tmp_path):
    import zipfile

    import pytest

    z = tmp_path / "takeout.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("Takeout/YouTube/abonnements/abonnements.csv", "a,b\n")
        f.writestr("Takeout/YouTube/historique/Historique des recherches.html",
                   '<div class="outer-cell">search</div>')
        f.writestr("Takeout/YouTube/playlists.json", '{"not": "history"}')
        f.writestr("Takeout/broken.json", "{oops")
    with pytest.raises(pipeline.NothingToImport) as exc:
        pipeline.import_path(conn, z)
    reasons = dict(exc.value.skipped)
    assert len(reasons) == 4
    assert "not a format" in reasons["Takeout/YouTube/abonnements/abonnements.csv"]
    assert "not the watch history" in reasons["Takeout/YouTube/historique/Historique des recherches.html"]
    assert "not a YouTube or Spotify" in reasons["Takeout/YouTube/playlists.json"]
    assert "not valid JSON" in reasons["Takeout/broken.json"]
    msg = exc.value.describe(source="my-upload.zip")
    assert msg.startswith("Nothing to import in my-upload.zip. Files found:")


def test_bad_zip_is_explained(conn, tmp_path):
    import pytest

    z = tmp_path / "half.zip"
    z.write_bytes(b"PK\x03\x04 truncated")
    with pytest.raises(pipeline.NothingToImport) as exc:
        pipeline.import_path(conn, z)
    assert "not a valid .zip" in str(exc.value)
