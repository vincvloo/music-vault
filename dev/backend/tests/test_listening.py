import json

import httpx

from vault import listening, pipeline


def entry(vid, time, channel="Artist - Topic", title=None):
    return {"header": "YouTube Music", "title": f"Watched {title or 'Song ' + vid}",
            "titleUrl": f"https://music.youtube.com/watch?v={vid}", "subtitles": [{"name": channel}], "time": time}


def load(conn, tmp_path, entries):
    f = tmp_path / "watch-history.json"
    f.write_text(json.dumps(entries), encoding="utf-8")
    pipeline.import_path(conn, f)


def est(conn):
    return dict(conn.execute("SELECT t.title, p.ms_estimated FROM plays p JOIN tracks t USING (track_id)").fetchall())


def test_parse_iso_duration():
    assert listening.parse_iso_duration("PT4M13S") == 253_000
    assert listening.parse_iso_duration("PT1H2S") == 3_602_000
    assert listening.parse_iso_duration("P0D") is None
    assert listening.parse_iso_duration("junk") is None


def test_estimate_cut_by_next_start(conn, tmp_path):
    load(conn, tmp_path, [
        entry("aaaaaaaaaaa", "2026-01-01T10:00:00Z", title="First"),
        entry("bbbbbbbbbbb", "2026-01-01T10:00:40Z", title="Second"),   # skipped after 40 s
        entry("ccccccccccc", "2026-01-01T12:00:00Z", title="Last"),     # nothing after it
        # a non-music video also ends the song before it
        {"header": "YouTube", "title": "Watched A vlog", "titleUrl": "https://www.youtube.com/watch?v=vvvvvvvvvvv",
         "subtitles": [{"name": "Some Vlogger"}], "time": "2026-01-01T10:02:00Z"},
    ])
    e = est(conn)
    assert e["First"] == 40_000
    assert e["Second"] == 80_000                 # vlog started 80 s later (default length is longer)
    assert e["Last"] == listening.DEFAULT_MS


def fake_youtube(lengths, fail=None):
    def handler(req: httpx.Request):
        if fail:
            return httpx.Response(403, json={"error": {"message": "quota", "errors": [{"reason": fail}]}})
        ids = req.url.params["id"].split(",")
        return httpx.Response(200, json={"items": [
            {"id": i, "contentDetails": {"duration": lengths[i]}} for i in ids if i in lengths]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_then_estimate(conn, tmp_path):
    load(conn, tmp_path, [entry("aaaaaaaaaaa", "2026-01-01T10:00:00Z", title="First"),
                          entry("bbbbbbbbbbb", "2026-01-01T11:00:00Z", title="Gone")])
    rep = listening.fetch_durations(conn, "k" * 39, fake_youtube({"aaaaaaaaaaa": "PT3M"}))
    assert (rep.requested, rep.fetched, rep.unavailable, rep.calls) == (2, 1, 1, 1)
    listening.estimate(conn)
    e = est(conn)
    assert e["First"] == 180_000 and e["Gone"] == listening.DEFAULT_MS
    # Already looked up: nothing is fetched again
    assert listening.fetch_durations(conn, "k" * 39, fake_youtube({})).requested == 0
    st = listening.status(conn)
    assert st["videos_with_length"] == 1 and st["videos_unavailable"] == 1 and st["plays_estimated"] == 2


def test_quota_error_is_explained(conn, tmp_path):
    load(conn, tmp_path, [entry("aaaaaaaaaaa", "2026-01-01T10:00:00Z")])
    rep = listening.fetch_durations(conn, "k" * 39, fake_youtube({}, fail="quotaExceeded"))
    assert "quota" in rep.error and rep.fetched == 0
    assert listening.status(conn)["videos_to_fetch"] == 1      # will be retried


def test_dashboard_hours_split(conn, tmp_path):
    from vault import metrics
    load(conn, tmp_path, [entry("aaaaaaaaaaa", "2026-01-01T10:00:00Z", title="First"),
                          entry("bbbbbbbbbbb", "2026-01-01T10:30:00Z", title="Second")])
    o = metrics.overview(conn, metrics.Filters())
    assert o["hours_exact"] == 0 and o["plays_estimated"] == 2
    assert o["hours_estimated"] == round(2 * listening.DEFAULT_MS / 3_600_000, 1) == o["hours"]
