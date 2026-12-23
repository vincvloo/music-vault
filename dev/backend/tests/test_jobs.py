"""Lookups that carry on by themselves, and stay stopped when you stopped them."""

import pytest

from vault import ai_languages, ai_styles, db, enrich, jobs


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(jobs, "_last_start", {})
    for name, module in (("musicbrainz", enrich), ("gemini_styles", ai_styles), ("gemini_languages", ai_languages)):
        monkeypatch.setattr(module, "start_job", lambda n=name: calls.append(n))
    return calls


def song(conn):
    conn.execute("""INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc)
                    VALUES ('t1', 'A', 'B', 'a::b', 'x', 'x')""")
    conn.execute("""INSERT INTO plays(play_id, track_id, played_at_utc, platform, source_type, timestamp_precision)
                    VALUES ('p1', 't1', '2026-01-01T10:00:00Z', 'youtube', 'test', 'second')""")
    conn.commit()


def test_musicbrainz_carries_on_until_you_stop_it(conn, started, monkeypatch):
    assert jobs.tick(conn) == []                       # nothing to look up
    song(conn)
    assert jobs.tick(conn) == ["musicbrainz"]
    assert jobs.tick(conn) == []                       # not again and again
    monkeypatch.setattr(jobs, "_last_start", {})       # the vault restarted
    jobs.stop(conn, "musicbrainz")
    assert jobs.tick(conn) == []
    jobs.start(conn, "musicbrainz")
    monkeypatch.setattr(jobs, "_last_start", {})
    assert jobs.tick(conn) == ["musicbrainz"]


def test_gemini_only_after_you_started_it(conn, started, monkeypatch):
    song(conn)
    db.set_setting(conn, ai_styles.KEY_SETTING, "test-key")
    assert jobs.tick(conn) == ["musicbrainz"]
    jobs.start(conn, "gemini_languages")
    monkeypatch.setattr(jobs, "_last_start", {})
    assert jobs.tick(conn) == ["musicbrainz", "gemini_languages"]
    db.set_setting(conn, ai_styles.KEY_SETTING, "")
    monkeypatch.setattr(jobs, "_last_start", {})
    assert jobs.tick(conn) == ["musicbrainz"]          # no key, no request
