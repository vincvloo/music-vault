"""Variety and streak stats, the home board and Your evolution."""

import json
from datetime import date

from vault import board, metrics, pipeline


def entry(vid, time, title, channel):
    return {"header": "YouTube Music", "title": f"Watched {title}", "time": time,
            "titleUrl": f"https://music.youtube.com/watch?v={vid}", "subtitles": [{"name": channel}]}


def load(conn, tmp_path, entries):
    f = tmp_path / "watch-history.json"
    f.write_text(json.dumps(entries), encoding="utf-8")
    pipeline.import_path(conn, f)


PLAYS = [
    entry("aaaaaaaaaaa", "2025-12-20T15:00:00Z", "Old Love", "Alpha - Topic"),
    entry("aaaaaaaaaaa", "2026-12-18T15:00:00Z", "Old Love", "Alpha - Topic"),
    entry("bbbbbbbbbbb", "2026-12-19T15:30:00Z", "New One", "Beta - Topic"),
    entry("bbbbbbbbbbb", "2026-12-20T16:00:00Z", "New One", "Beta - Topic"),
    entry("ccccccccccc", "2026-12-20T16:05:00Z", "Third", "Alpha - Topic"),
]


def test_variety_and_days(conn, tmp_path):
    load(conn, tmp_path, PLAYS)
    v = metrics.variety(conn, metrics.Filters())
    assert (v["songs"], v["songs_once"], v["artists"]) == (3, 1, 2)
    d = metrics.listening_days(conn, metrics.Filters())
    assert d["days"] == 4 and d["longest_streak"] == 3


def test_board(conn, tmp_path):
    load(conn, tmp_path, PLAYS)
    b = board.board(conn, today=date(2026, 12, 20))
    assert [t["title"] for t in b["on_repeat"]][0] == "New One"
    assert b["this_day"]["plays"] == 1 and b["this_day"]["tracks"][0]["title"] == "Old Love"
    assert b["streak"]["record"] == 3
    assert b["milestone"]["artist"] == "Alpha" and b["milestone"]["goal"] == 100
    assert b["discovery"]["new_pct"] == 67 and sum(b["clock"]) == 5


def test_evolution(conn, tmp_path):
    load(conn, tmp_path, [*PLAYS, entry("ddddddddddd", "2025-12-28T10:00:00Z", "Late", "Gamma - Topic")])
    full = board.evolution(conn, same_months=False, today=date(2026, 12, 20))
    y25, y26 = full["years"]
    assert (y25["plays"], y26["plays"]) == (2, 4)
    assert y26["top_tracks"][0]["title"] == "New One" and y26["new_songs_pct"] == 67
    assert y26["new_artists"] == 1 and y25["new_artists"] == 2     # Beta started in 2026; Alpha and Gamma in 2025
    assert y26["plays_change_pct"] == 100 and y26["peak_hour"] == 15
    assert [m["month"] for m in y26["months"]] == ["2026-12"]
    # Same months: 2025 only counts up to 20 December, so the 28 December play drops out
    same = board.evolution(conn, same_months=True, today=date(2026, 12, 20))
    assert same["years"][0]["plays"] == 1 and same["years"][1]["plays_change_pct"] == 300
    assert len(same["years"][0]["months"][0]["top_tracks"]) == 2      # months stay whole


def test_undo_puts_a_proposal_back(conn):
    from vault import db, proposals
    conn.execute("INSERT INTO tracks(track_id, artist, title, canonical_key, search_fallback, created_at_utc) VALUES ('t1', 'A', 'S', 'a::s', 'A S', '2026-01-01T00:00:00Z')")
    conn.execute("INSERT INTO love_proposals(track_id, status, reason, proposed_at_utc) VALUES ('t1', 'pending', 'x', ?)", (db.utc_now(),))
    proposals.decide(conn, "t1", "accept")
    assert conn.execute("SELECT is_loved FROM track_love WHERE track_id = 't1'").fetchone()[0] == 1
    proposals.decide(conn, "t1", "undo")
    assert conn.execute("SELECT COUNT(*) FROM track_love WHERE track_id = 't1'").fetchone()[0] == 0
    assert conn.execute("SELECT status FROM love_proposals WHERE track_id = 't1'").fetchone()[0] == "pending"
