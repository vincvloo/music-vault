"""Song languages from Gemini (a fake one: nothing leaves the test), and playlists by language."""

import json

import httpx

from vault import ai_languages, ai_styles, db, playlists
from vault.playlists import Filters


def song(conn, tid, artist, title, plays=1):
    conn.execute("""INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc)
                    VALUES (?, ?, ?, ?, ?, '2020-01-01T00:00:00Z')""", (tid, artist, title, f"{artist}::{title}", title))
    for i in range(plays):
        conn.execute("""INSERT INTO plays(play_id, track_id, played_at_utc, platform, source_type, timestamp_precision)
                        VALUES (?, ?, ?, 'youtube', 'test', 'second')""", (f"{tid}{i}", tid, f"2026-01-01T10:{i:02d}:00Z"))


def fake(answer, seen):
    def handler(request):
        seen.append(json.loads(request.content)["contents"][0]["parts"][0]["text"])
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_detect_and_play_by_language(conn):
    song(conn, "t1", "Orelsan", "La Quête", plays=3)
    song(conn, "t2", "Rammstein", "Sonne", plays=2)
    song(conn, "t3", "Unknown Band", "Track 7")
    song(conn, "t4", "Ludovico Einaudi", "Nuvole Bianche")
    song(conn, "t5", "Sia", "Snowman", plays=0)             # never played, not loved: skipped
    conn.execute("INSERT INTO track_tags(track_id, kind, value, source) VALUES ('t2', 'language', 'German', 'excel')")
    db.set_setting(conn, ai_styles.KEY_SETTING, "k" * 39)
    assert [s["track_id"] for s in ai_languages.to_detect(conn)] == ["t1", "t4", "t3"]   # the sheet's tag wins

    seen = []
    answer = [{"id": 1, "language": "french"}, {"id": 2, "language": "Instrumental"}, {"id": 3, "language": None}]
    job = ai_languages.run(conn, ai_languages.Job(), pause=0, client=fake(answer, seen))
    assert (job.done, job.found, job.last_error) == (3, 2, None)
    assert "1. Orelsan — La Quête" in seen[0] and "Rammstein" not in seen[0]
    assert ai_languages.to_detect(conn) == []                                         # unknown ones aren't asked again
    st = ai_languages.status(conn)
    assert st["songs_with_language"] == 3 and st["unknown"] == 1 and st["by_source"] == {"ai": 2, "excel": 1}

    french = playlists.playlist(conn, "all", Filters(language="French"))
    assert [t["track_id"] for t in french["tracks"]] == ["t1"] and french["title"] == "French"
    langs = {lang["language"]: lang["tracks"] for lang in playlists.overview(conn)["languages"]}
    assert langs == {"French": 1, "German": 1, "Instrumental": 1}
