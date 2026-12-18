from vault import db
from vault.dedupe import find_duplicate, merge_into
from vault.matching import Matcher, TrackInput, merge_tracks
from vault.normalize import clean


def ti(artist, title, **kw):
    return TrackInput(clean(artist, title), **kw)


def test_new_then_canonical(conn):
    m = Matcher(conn)
    a = m.match(ti("Radiohead", "Creep"))
    b = m.match(ti("RADIOHEAD", "Creep (Official Video)"))
    assert a.method == "new"
    assert b.method == "canonical" and b.track_id == a.track_id


def test_exact_id(conn):
    m = Matcher(conn)
    a = m.match(ti("Radiohead", "Creep", youtube_video_id="abc"))
    b = m.match(ti("Some Channel", "totally different", youtube_video_id="abc"))
    assert b.method == "exact_id" and b.track_id == a.track_id


def test_fuzzy_match_typo(conn):
    m = Matcher(conn)
    a = m.match(ti("Radiohead", "Weird Fishes Arpeggi"))
    b = m.match(ti("Radiohead", "Weird Fishes Arpegi"))
    assert b.method == "fuzzy" and b.track_id == a.track_id
    # the variant spelling is remembered as an alias
    c = Matcher(conn).match(ti("Radiohead", "Weird Fishes Arpegi"))
    assert c.track_id == a.track_id


def test_fuzzy_does_not_merge_subset_titles(conn):
    m = Matcher(conn)
    a = m.match(ti("Taylor Swift", "Love Story"))
    b = m.match(ti("Taylor Swift", "Love"))
    assert b.track_id != a.track_id


def test_variant_not_merged(conn):
    m = Matcher(conn)
    a = m.match(ti("Radiohead", "Creep"))
    b = m.match(ti("Radiohead", "Creep (Live)"))
    assert a.track_id != b.track_id


def test_ambiguous_flag(conn):
    m = Matcher(conn)
    a = m.match(ti("Radiohead", "Creep"))
    b = m.match(ti("Radiohead", "Creeps"))  # ~91: close but below auto-match
    assert b.method == "new" and b.ambiguous_with == a.track_id


def _play(conn, tid, at, source="youtube_takeout", precision="second", **kw):
    pid = db.new_id()
    conn.execute(
        """INSERT INTO plays(play_id, track_id, platform, source_type, played_at_utc,
             timestamp_precision, ms_played) VALUES (?, ?, 'spotify', ?, ?, ?, ?)""",
        (pid, tid, source, at, precision, kw.get("ms_played")),
    )
    return pid


def test_dedupe_window(conn):
    tid = Matcher(conn).match(ti("A", "B")).track_id
    _play(conn, tid, "2024-01-01T10:00:00Z", source="listenbrainz")
    assert find_duplicate(conn, tid, "spotify", "2024-01-01T10:01:00Z", "second")
    assert not find_duplicate(conn, tid, "spotify", "2024-01-01T10:05:00Z", "second")
    assert find_duplicate(conn, tid, "spotify", "2024-01-01T10:01:50Z", "minute")


def test_dedupe_richer_wins(conn):
    tid = Matcher(conn).match(ti("A", "B")).track_id
    _play(conn, tid, "2024-01-01T10:00:00Z", source="listenbrainz")
    existing = find_duplicate(conn, tid, "spotify", "2024-01-01T10:00:30Z", "second")
    merge_into(conn, existing, {
        "source_type": "spotify_extended", "ms_played": 200000, "is_complete": 1,
        "timestamp_precision": "second", "played_at_utc": "2024-01-01T10:00:30Z",
    })
    row = conn.execute("SELECT * FROM plays").fetchone()
    assert row["ms_played"] == 200000 and row["source_type"] == "spotify_extended"


def test_merge_tracks(conn):
    m = Matcher(conn)
    a = m.match(ti("Radiohead", "Creep")).track_id
    b = m.match(ti("Radio head", "Creeep")).track_id
    _play(conn, a, "2024-01-01T10:00:00Z")
    _play(conn, b, "2024-01-01T10:00:00Z")  # collides after merge
    _play(conn, b, "2024-02-01T10:00:00Z")
    merge_tracks(conn, a, b)
    assert conn.execute("SELECT COUNT(*) FROM plays WHERE track_id = ?", (a,)).fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 1
    assert Matcher(conn).match(ti("Radio head", "Creeep")).track_id == a
