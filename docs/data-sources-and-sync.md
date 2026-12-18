# Data sources & sync

## Overview

| Source | Kind | Covers | Timestamps | When |
|---|---|---|---|---|
| Spotify Extended Streaming History | Manual export (≤30 days to arrive) | Full Spotify lifetime | Exact (ms played, end time) | Initial backfill, full rebuild after a gap |
| Spotify "Account data" | Manual export (~5 days) | About the last 12 months | Minute precision, no track URI | Regular top-up if ListenBrainz isn't set up |
| ListenBrainz (Spotify connected) | Free open API, polled | New Spotify plays | Exact (start time) | Ongoing, hourly |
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

- One-time setup: create a free ListenBrainz account, then connect Spotify under *Settings → Music services*. ListenBrainz then records your Spotify plays. **To verify:** that this works with a Spotify Free account (see [open-questions.md](open-questions.md)).
- The vault polls `GET https://api.listenbrainz.org/1/user/{user}/listens?min_ts={last_synced_unix}` with the user token in the `Authorization: Token …` header, and pages until nothing new comes back.
- Each listen has `listened_at` (unix seconds, start time) and `track_metadata` (`artist_name`, `track_name`, `release_name`, `additional_info.spotify_id`, `duration_ms` when known).
- Respect the `X-RateLimit-*` response headers.
- If ListenBrainz isn't configured, the Spotify source is "export only" and the app shows reminders (see *Staleness*).

## YouTube & YouTube Music

### Why not the YouTube Data API or ytmusicapi

The YouTube Data API has not exposed watch history since 2016 (the history playlist returns empty). YouTube Music has no official API. `ytmusicapi` works through browser cookies and is unofficial, so it's not used.

### Google Takeout (initial backfill, fallback)

- takeout.google.com → *YouTube and YouTube Music* → history → **JSON format** (the default is HTML).
- File: `watch-history.json`. Each entry has `header` ("YouTube" or "YouTube Music"), `title` ("Watched …"), `titleUrl` (watch URL with video id), `subtitles[0].name` (channel), `time` (ISO-8601 UTC).
- **No duration**, so `ms_played` is unknown for YouTube plays (`is_complete` = null).

### Google Data Portability API (ongoing, daily)

Official Google API for EU/EEA users that runs Takeout-style exports from code.

- One-time setup: a Google Cloud project with the Data Portability API enabled, OAuth client of type *Desktop*, you added as test user. Scope: `https://www.googleapis.com/auth/dataportability.myactivity.youtube`.
- Consent: **time-based access (180 days)**. The app shows when consent expires and asks you to re-approve.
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
4. Otherwise → `staging_raw` with status `non_music_candidate`, ignored for stats unless you approve it in the review screen. Approving a channel can whitelist it.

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
