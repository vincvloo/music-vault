"""Spotify's two exports cover the same plays: importing both must not count anything twice."""

import pytest

from vault import pipeline
from vault.parsers import spotify


def account(end, artist, title, ms):
    return {"endTime": end, "artistName": artist, "trackName": title, "msPlayed": ms}


def extended(end, artist, title, ms, uri):
    return {"ts": end, "master_metadata_album_artist_name": artist, "master_metadata_track_name": title,
            "ms_played": ms, "spotify_track_uri": f"spotify:track:{uri}", "platform": "android"}


ACCOUNT = [account("2026-07-20 19:14", "Kenny", "Bend It Back", 168960),
           account("2026-07-20 19:17", "Kenny", "Bend It Back", 168960),       # twice in a row
           account("2026-07-20 19:20", "Alpha", "Other", 151380)]
EXTENDED = [extended("2026-07-20T19:14:10Z", "Carla", "Bend It Back", 168960, "k"),
            extended("2026-07-20T19:17:05Z", "Carla", "Bend It Back", 168960, "k"),
            extended("2026-07-20T19:20:30Z", "Alpha", "Other", 151380, "o"),
            extended("2026-07-20T21:00:00Z", "Alpha", "Other", 151380, "o")]    # only in this one


@pytest.mark.parametrize("extended_first", [False, True])
def test_both_exports(conn, extended_first):
    steps = [lambda: pipeline.import_plays(conn, spotify.parse_account_data(ACCOUNT), "spotify_account_data"),
             lambda: pipeline.import_plays(conn, spotify.parse_extended(EXTENDED), "spotify_extended")]
    first, second = (s() for s in (steps[::-1] if extended_first else steps))
    assert first.plays_added + second.plays_added == 4
    assert {r[0] for r in conn.execute("SELECT source_type FROM plays")} == {"spotify_extended"}
    assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM tracks WHERE spotify_uri IS NULL").fetchone()[0] == 0


def test_a_play_dated_at_its_end(conn):
    pipeline.import_plays(conn, spotify.parse_account_data(ACCOUNT[2:]), "spotify_account_data")
    conn.execute("UPDATE plays SET played_at_utc = '2026-07-20T19:20:31Z', timestamp_precision = 'second'")   # from ListenBrainz
    r = pipeline.import_plays(conn, spotify.parse_extended(EXTENDED[2:3]), "spotify_extended")
    assert (r.plays_added, r.duplicates_skipped) == (0, 1)
    assert conn.execute("SELECT played_at_utc FROM plays").fetchone()[0] == "2026-07-20T19:17:58Z"


def test_a_song_the_vault_spells_differently(conn):
    pipeline.import_plays(conn, spotify.parse_account_data([account("2026-07-20 19:14", "Limp", "Behind Blue Eye", 122325)]),
                          "spotify_account_data")
    conn.execute("UPDATE plays SET played_at_utc = '2026-07-20T19:14:20Z'")
    r = pipeline.import_plays(conn, spotify.parse_extended(
        [extended("2026-07-20T19:14:20Z", "Limp", "Behind Blue Eyes", 122325, "b")]), "spotify_extended")
    assert (r.plays_added, r.duplicates_skipped) == (0, 1)


def test_same_length_but_another_song(conn):
    pipeline.import_plays(conn, spotify.parse_account_data([account("2026-07-20 19:14", "Limp", "Intro", 60000)]),
                          "spotify_account_data")
    r = pipeline.import_plays(conn, spotify.parse_extended(
        [extended("2026-07-20T19:14:20Z", "Limp", "Rollin", 60000, "r")]), "spotify_extended")
    assert r.plays_added == 1
