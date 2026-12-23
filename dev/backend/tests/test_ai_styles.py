"""Songs without a style, and Gemini's suggestions (with a fake Gemini: nothing leaves the test)."""

import json

import httpx
import pytest

from vault import ai_styles, db


def track(conn, tid, artist, title, plays=0):
    conn.execute("""INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc)
                    VALUES (?, ?, ?, ?, ?, '2020-01-01T00:00:00Z')""", (tid, artist, title, f"{artist}::{title}", title))
    for i in range(plays):
        conn.execute("""INSERT INTO plays(play_id, track_id, played_at_utc, platform, source_type, timestamp_precision)
                        VALUES (?, ?, ?, 'youtube', 'test', 'second')""", (f"{tid}{i}", tid, f"2026-01-01T10:{i:02d}:00Z"))


def fill(conn):
    track(conn, "t1", "Lujipeka", "Puzzle", plays=5)
    track(conn, "t2", "Lujipeka", "Poupée Russe", plays=2)
    track(conn, "t3", "ASAPScience", "Periodic Table Song", plays=3)
    track(conn, "t4", "Nobody Knows", "Song", plays=1)
    conn.execute("INSERT INTO artist_info(artist_key, name, status, fetched_at_utc) VALUES ('lujipeka', 'Lujipeka', 'found', 'x')")
    conn.commit()


def gemini(answer, seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_missing_groups_by_artist_with_reasons(conn):
    fill(conn)
    m = ai_styles.missing(conn)
    assert (m["songs"], m["artists"]) == (4, 3)
    first = m["rows"][0]
    assert first["artist"] == "Lujipeka" and first["songs"] == 2 and first["plays"] == 7 and first["reason"] == "no_tags"
    assert {r["reason"]: r["artists"] for r in m["reasons"]} == {"not_looked_up": 2, "no_tags": 1}
    assert ai_styles.missing(conn, reason="not_looked_up")["count"] == 2


def test_ask_needs_your_key(conn):
    fill(conn)
    with pytest.raises(RuntimeError, match="API key"):
        ai_styles.ask(conn, ai_styles.to_ask(conn))


def test_ask_review_and_accept(conn):
    fill(conn)
    db.set_setting(conn, ai_styles.KEY_SETTING, "k" * 39)
    seen = []
    answer = [{"id": 1, "styles": ["French hip hop", "Pop rap"], "not_music": False},
              {"id": 2, "styles": [], "not_music": True},
              {"id": 3, "styles": [], "not_music": False}]
    job = ai_styles.run(conn, ai_styles.Job(), pause=0, client=gemini(answer, seen))
    assert (job.done, job.styled, job.last_error) == (3, 1, None)
    body = json.loads(seen[0].content)["contents"][0]["parts"][0]["text"]
    assert "Lujipeka — songs: Puzzle; Poupée Russe" in body             # only names and titles are sent
    assert seen[0].headers["x-goog-api-key"] == "k" * 39
    assert ai_styles.to_ask(conn) == []                                  # nobody is asked twice

    m = ai_styles.missing(conn, reason="ai_pending")
    luji = next(r for r in m["rows"] if r["artist"] == "Lujipeka")
    assert luji["ai"]["styles"] == ["French hip hop", "Pop rap"]
    assert next(r for r in m["rows"] if r["artist"] == "ASAPScience")["ai"]["not_music"] is True

    assert ai_styles.accept_all(conn) == 1                               # only real styles, not "not music"
    row = conn.execute("SELECT primary_style, style_source FROM tracks WHERE track_id = 't1'").fetchone()
    assert tuple(row) == ("Hip-hop", "ai")
    assert ai_styles.missing(conn)["artists"] == 2

    ai_styles.decide(conn, "lujipeka", True, ["Pop rap"])                # your own pick replaces the AI's
    assert json.loads(conn.execute("SELECT secondary_styles_json FROM tracks WHERE track_id = 't1'").fetchone()[0]) == ["Pop rap"]
    ai_styles.decide(conn, "lujipeka", False)                            # rejecting takes them back
    assert conn.execute("SELECT primary_style FROM tracks WHERE track_id = 't1'").fetchone()[0] is None


def test_quota_stops_the_job(conn):
    fill(conn)
    db.set_setting(conn, ai_styles.KEY_SETTING, "k" * 39)
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429, json={})))
    job = ai_styles.run(conn, ai_styles.Job(), pause=0, client=client)
    assert "quota" in job.last_error and job.done == 0


def test_parse_tolerates_code_fences():
    assert ai_styles._parse('```json\n[{"id": 1, "styles": ["synth-pop"]}]\n```', 1) == {1: (["Synth-pop"], False)}


def test_check_key_asks_google():
    seen = []

    def handler(request):
        seen.append(request)
        ok = request.headers["x-goog-api-key"] == "AQ.good-key-in-a-newer-format_123"
        return httpx.Response(200 if ok else 400, json={} if ok else {"error": {"message": "API key not valid."}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert ai_styles.KEY_FORMAT.fullmatch("AQ.good-key-in-a-newer-format_123")
    assert ai_styles.check_key("AQ.good-key-in-a-newer-format_123", client) is None
    assert ai_styles.check_key("AIzaSyWrongWrongWrongWrongWrongWrong12", client) == "Google refused this key (400): API key not valid."
    assert seen[0].url.host == "generativelanguage.googleapis.com" and "AQ." not in str(seen[0].url)   # key in a header only
