# Data sources & sync

## Overview

| Source | Kind | Covers | Timestamps | When |
|---|---|---|---|---|
| Spotify Extended Streaming History | Manual export (≤30 days to arrive) | Full Spotify lifetime | Exact (ms played, end time) | Initial backfill, full rebuild after a gap |
| Spotify "Account data" | Manual export (~5 days) | About the last 12 months | Minute precision, no track URI | Regular top-up if ListenBrainz isn't set up |
| ListenBrainz (Spotify connected) | Free open API, polled | New Spotify plays (from the day it's linked) | Exact second, start or end of the play | Ongoing, hourly |
| Google Takeout – YouTube history | Manual export | YouTube + YouTube Music lifetime | Exact | Initial backfill, fallback |
| Google Data Portability API | Official API, daily | New YouTube + YouTube Music activity | Exact | Ongoing, every 24 h |
| Legacy Excel | One-time file | Curated loved list | None | Initial import only |

## Spotify

### Why not the Spotify Web API

Since February 2026, Spotify apps in the Personal tier (formerly Development Mode) need the app owner to have **Premium**. The account here is Free, so the Spotify Web API (including `recently-played`, which only returns the last 50 plays anyway) is not used. If you get Premium later, an hourly `recently-played` poll can be added as another sync source.

### Extended Streaming History (initial backfill)

- Request at spotify.com → Account → Privacy → "Extended streaming history".
- Files: `Streaming_History_Audio_*.json` (older exports: `endsong_*.json`).
- Useful fields: `ts` (UTC, **end** of playback), `ms_played`, `master_metadata_track_name`, `master_metadata_album_artist_name`, `master_metadata_album_album_name`, `spotify_track_uri`, `platform`, `conn_country`, `reason_start`, `reason_end`, `shuffle`, `skipped`, `offline`, `incognito_mode`.
- Podcast rows (`episode_name` set, track name null) are skipped.
- **Play start time = `ts − ms_played`**. All sources store the start time so duplicates can be compared.

### Account data (regular top-up, fallback)

- Request "Account data" on the same page; arrives in about 5 days.
- File: `StreamingHistory_music_*.json` with `endTime` ("YYYY-MM-DD HH:MM", UTC), `artistName`, `trackName`, `msPlayed`.
- No track URI and only minute precision, so matching relies on text and duplicate detection uses a wider time window (see [ingestion-and-matching.md](ingestion-and-matching.md)).

### ListenBrainz (ongoing, preferred)

- One-time setup: create a free ListenBrainz account, then connect Spotify under *Settings → Music services* ("Activate both features" or "Record listening history"). **Confirmed working with a Spotify Free account** (December 2026): ListenBrainz uses its own Spotify app, so the Premium rule above doesn't apply. It records plays from the moment it's linked, never the past, and a play can take several minutes to appear.
- Listens are public on ListenBrainz, so the vault needs only the user name (Settings → Spotify sync), no token. Code: `vault/listenbrainz_sync.py`.
- Every hour it calls `GET https://api.listenbrainz.org/1/user/{user}/listens?min_ts=…&max_ts=…&count=1000`, paging backwards. `min_ts` is the newest listen already imported minus one day, because ListenBrainz may add a play some time after it happened; already-imported listens are skipped by their event key.
- Each listen has `listened_at` (unix seconds) and `track_metadata` (`artist_name`, `track_name`, `release_name`, `additional_info.spotify_id`, `artist_names`, `duration_ms`, `isrc`). Only Spotify listens are kept (`music_service` = spotify.com or a Spotify track id): YouTube already comes from Google.
- `listened_at` may be the start or the end of the play. A ListenBrainz play and an export play of the same track at most one song apart are treated as the same play (the export's richer data wins); see `dedupe.py`.
- On HTTP 429 it waits `X-RateLimit-Reset-In` seconds. The dashboard warns when the sync fails for a day, or when no Spotify play arrived for 7 days (the Spotify link on ListenBrainz may have expired).
- If ListenBrainz isn't configured, the Spotify source is "export only" and the app shows reminders (see *Staleness*).

## YouTube & YouTube Music

### Why not the YouTube Data API or ytmusicapi

The YouTube Data API has not exposed watch history since 2016 (the history playlist returns empty). YouTube Music has no official API. `ytmusicapi` works through browser cookies and is unofficial, so it's not used.

The YouTube Data API *is* used, with your own free key, for public video details only: `videos.list` (50 videos per call, 1 quota unit) gives each video's length (for the listening-time estimate) and category (for sorting music from the rest). See `vault/listening.py`.

### Google Takeout (initial backfill, fallback)

- takeout.google.com → *YouTube and YouTube Music* → history → **JSON format** (the default is HTML).
- File: `watch-history.json`. Each entry has `header` ("YouTube" or "YouTube Music"), `title` ("Watched …"), `titleUrl` (watch URL with video id), `subtitles[0].name` (channel), `time` (ISO-8601 UTC).
- **No duration**, so `ms_played` is unknown for YouTube plays (`is_complete` = null).

### Google Data Portability API (ongoing, daily)

Official Google API for EU/EEA users that runs Takeout-style exports from code.

- One-time setup: a Google Cloud project with the Data Portability API enabled, OAuth client of type *Desktop*, you added as test user. Scope: `https://www.googleapis.com/auth/dataportability.myactivity.youtube`.
- Consent: time-based access. While the Google app stays in *Testing* mode, Google limits it to **7 days**; the dashboard warns a day before and **Reconnect** in Settings renews it. Google refuses a new request while an access is active, so Reconnect first gives the current one back (`authorization:reset`, for the whole Google Cloud project: other apps using it may have to reconnect). Publishing the app would allow longer access but needs Google's verification.
- The OAuth client is your own (pasted into Settings → YouTube sync), signed in from the PC through a loopback redirect with PKCE. Code: `vault/google_sync.py`.
- Flow:
  1. `portabilityArchive.initiate` with resource `myactivity.youtube` and `start_time` = last successful sync
  2. poll `getPortabilityArchiveState` until complete
  3. download the archive from the returned URLs
  4. parse it with the same parser as Takeout
- With time-based access, a new export can run **once every 24 h**.

### Music vs. non-music on YouTube

Regular YouTube history includes everything you watched, not just music. Classification:

1. `header = "YouTube Music"` → music.
2. Channel name ends with ` - Topic`, or contains `VEVO` → music.
3. Title matches an existing track in the catalog (see matching) → music.
4. The channel is the official channel of an artist already in the catalog → music.
5. You approved the channel (**Music**) → music from now on; you marked it **Not music** → ignored from now on (Review → Ignored channels can undo it).
6. YouTube files the video under **Music** (category 10, from the YouTube Data API) and it has a channel → music. Videos without a channel are usually ads and are never imported this way. Review lists these channels so a wrong one can be taken out.
7. YouTube files it under a clearly non-music category (Gaming, News, Education, Science & Technology, Howto & Style, Sports, Travel, Autos, Pets, Nonprofits, Trailers) → set aside; Undo per category in Review.
8. Otherwise → `staging_raw` with status `non_music_candidate`, ignored for stats until you decide in Review. Entertainment, People & Blogs, Comedy and Film often hold music, so they stay there.

Set-aside and ignored videos still mark the end of the song played before them, for the listening-time estimate.

## Sync engine

- Runs inside the Python backend, **only while the backend is running** (no Windows service in v1).
- **Hourly scheduler**: on each tick, every enabled source that is due runs.
  - ListenBrainz is due every hour.
  - Data Portability is due when ≥ 24 h have passed since its last run.
- **Pause toggle**: stops scheduled runs; Refresh still works.
- **Refresh button**: runs ListenBrainz immediately. For YouTube it shows "next sync available at …" if the 24 h window hasn't passed.
- Every run is recorded in `sync_runs`; each source's state lives in `sync_sources` (see [schema.md](schema.md)).
- Failures (network, 429, expired consent) are logged and shown in a status banner. Retries back off and never spin in a loop.

## Gap detection & staleness

A **gap** means plays may be missing between what the vault has and what a source just returned.

- **On ListenBrainz sync**: if the source has been unreachable or disconnected long enough that ListenBrainz may not have recorded plays, show a warning. Spotify itself is not readable without Premium, so the real check comes with the next export.
- **On any export import**: compare the export's date range with existing plays from that platform.
  - If the export's **earliest** play is later than the vault's **latest** play for that platform → **gap**. Suggest requesting a Spotify Extended Streaming History or a full Takeout.
  - If they overlap → import normally; duplicates are removed.
- **Staleness reminders** (dashboard banner):
  - Spotify, export-only mode: "Spotify data is N days old — request Account data" once N > 30.
  - YouTube: if the Data Portability consent has expired or syncs keep failing for more than 3 days.

## Legacy Excel

One-time import. See [ingestion-and-matching.md](ingestion-and-matching.md#legacy-excel).
