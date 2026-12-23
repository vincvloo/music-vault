"""Artists that may not be music, and your answer."""

import json

from vault import not_music, pipeline


def song(conn, tid, artist, title, plays, platform="youtube", channel=None):
    conn.execute("""INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc)
                    VALUES (?, ?, ?, ?, ?, '2020-01-01T00:00:00Z')""", (tid, artist, title, f"{artist}::{title}", title))
    for i in range(plays):
        pid, sid = f"{tid}p{i}", f"{tid}s{i}"
        conn.execute("""INSERT INTO plays(play_id, track_id, played_at_utc, platform, source_type, timestamp_precision)
                        VALUES (?, ?, ?, ?, 'youtube_takeout', 'second')""", (pid, tid, f"2026-01-0{i + 1}T10:00:00Z", platform))
        conn.execute("""INSERT INTO staging_raw(staging_id, source_type, source_event_key, payload_json, ingested_at_utc,
                                                processing_status, play_id)
                        VALUES (?, 'youtube_takeout', ?, ?, '2026-01-01T00:00:00Z', 'processed', ?)""",
                     (sid, sid, json.dumps({"title": f"Watched {title}", "subtitles": [{"name": channel or artist}]}), pid))


def fill(conn):
    song(conn, "s1", "Golden Moustache", "UN MONDE SANS RAP", 3)
    song(conn, "s2", "Orelsan", "La Quête", 2, platform="youtube_music")
    song(conn, "s3", "Sketchy Channel", "Prank", 2)
    song(conn, "s3b", "Sketchy Channel", "Live", 1, platform="youtube_music")
    for key, status in (("golden_moustache", "not_found"), ("sketchy_channel", "found")):
        conn.execute("INSERT INTO artist_info(artist_key, name, status, fetched_at_utc) VALUES (?, ?, ?, 'x')", (key, key, status))
    conn.execute("""INSERT INTO ai_style_suggestions(artist_key, name, styles_json, not_music, status, created_at_utc)
                    VALUES ('sketchy_channel', 'Sketchy Channel', '[]', 1, 'pending', 'x')""")
    conn.execute("""INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc, primary_style)
                    VALUES ('s4', 'Styled', 'Song', 'styled::song', 'x', 'x', 'Rock')""")
    conn.commit()


def test_candidates_need_signs(conn):
    fill(conn)
    c = not_music.candidates(conn)
    assert [a["artist"] for a in c["rows"]] == ["Sketchy Channel", "Golden Moustache"]    # Gemini's word weighs most
    assert [s["sign"] for s in c["rows"][1]["signs"]] == ["mb_not_found", "only_youtube"]
    assert c["rows"][0]["youtube_plays"] == 2 and c["rows"][0]["other_plays"] == 1


def test_not_music_takes_youtube_plays_out_and_music_keeps(conn):
    fill(conn)
    r = not_music.decide(conn, "sketchy_channel", is_music=False)
    assert r == {"artist": "Sketchy Channel", "plays_removed": 2, "plays_kept": 1, "channels": ["Sketchy Channel"]}
    assert conn.execute("SELECT COUNT(*) FROM plays WHERE track_id = 's3'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM plays WHERE track_id = 's3b'").fetchone()[0] == 1   # YouTube Music stays
    assert "Sketchy Channel" in pipeline.channel_blocklist(conn)                                  # undo in Ignored channels
    assert pipeline.ignored_channels(conn)[0] == {"channel": "Sketchy Channel", "videos": 2, "last": None}

    not_music.decide(conn, "golden_moustache", is_music=True)
    assert conn.execute("SELECT COUNT(*) FROM plays WHERE track_id = 's1'").fetchone()[0] == 3
    assert not_music.candidates(conn)["rows"] == [] and not_music.candidates(conn)["decided"] == {"music": 1, "not_music": 1}
