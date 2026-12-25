# Database schema (SQLite)

Conventions:

- One SQLite file, `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`.
- IDs are UUID text, timestamps are ISO-8601 UTC text, and JSON columns are text.
- Types are kept portable so a later move to Postgres stays simple.
- Schema changes go through numbered migration files.

Changes from the original spec are marked **(new)** or **(changed)**.

## Ingestion

### `staging_raw`
Every record from every source lands here first, unchanged.

| Column | Type | Notes |
|---|---|---|
| staging_id | TEXT PK | UUID |
| source_type | TEXT | `spotify_extended`, `spotify_account_data`, `listenbrainz`, `youtube_takeout`, `youtube_portability`, `excel_legacy` **(changed)** |
| source_event_key | TEXT UNIQUE | **(new)** Deterministic hash of the raw record, so importing the same file twice creates no new rows |
| import_batch_id | TEXT FK → sync_runs | **(new)** |
| payload_json | TEXT | Raw record |
| ingested_at_utc | TEXT | |
| processing_status | TEXT | `pending`, `processed`, `ambiguous_review`, `non_music_candidate` **(new)**, `ignored` **(new)**, `failed` |
| confidence_score | REAL NULL | Match certainty, 0–1 |
| play_id | TEXT NULL FK → plays | **(new)** Resulting play, if any |
| candidate_track_id | TEXT NULL FK → tracks | **(new)** Close existing track, for the review queue |

### `sync_sources` **(new)**
One row per source.

| Column | Type | Notes |
|---|---|---|
| source_type | TEXT PK | |
| enabled | INTEGER | |
| paused | INTEGER | Global pause also applies |
| last_success_at_utc | TEXT NULL | |
| last_event_at_utc | TEXT NULL | Newest play seen from this source |
| next_allowed_at_utc | TEXT NULL | e.g. Data Portability's 24 h window |
| consent_expires_at_utc | TEXT NULL | Data Portability time-based access |
| last_error | TEXT NULL | |

### `sync_runs` **(new)**
Log of every sync and import.

| Column | Type | Notes |
|---|---|---|
| run_id | TEXT PK | |
| source_type | TEXT | |
| trigger | TEXT | `schedule`, `refresh_button`, `file_import` |
| started_at_utc / finished_at_utc | TEXT | |
| status | TEXT | `ok`, `partial`, `failed` |
| records_in / plays_added / duplicates_skipped | INTEGER | |
| gap_detected | INTEGER | See gap detection |
| notes | TEXT NULL | |

## Catalog

### `tracks`

| Column | Type | Notes |
|---|---|---|
| track_id | TEXT PK | |
| title | TEXT | Clean display title |
| artist | TEXT | Clean display artist (primary artist) |
| album | TEXT NULL | **(new)** |
| canonical_key | TEXT UNIQUE | `artist_slug::title_slug` |
| duration_ms | INTEGER NULL | **(new)** Needed for `is_complete` |
| release_year | INTEGER NULL | For the nostalgia gap |
| spotify_uri | TEXT NULL | `spotify:track:…` |
| youtube_video_id | TEXT NULL | **(changed)** Store the id; build the URLs |
| musicbrainz_recording_id | TEXT NULL | **(new)** |
| isrc | TEXT NULL | **(new)** |
| search_fallback | TEXT | `"{artist} {title}"` |
| primary_style | TEXT NULL | |
| secondary_styles_json | TEXT | JSON array |
| style_source | TEXT | `manual`, `musicbrainz`, `ai_enriched`, `unclassified` **(changed** from `style_confidence`**)** |
| created_at_utc | TEXT | |

### `track_aliases` **(new)**
Every raw artist/title variant seen, and the track it was matched to, so the same variant is never matched again.

| Column | Type | Notes |
|---|---|---|
| alias_key | TEXT PK | Normalized raw `artist::title`, or `spotify:…` / `yt:…` id |
| track_id | TEXT FK | |
| match_method | TEXT | `exact_id`, `canonical`, `fuzzy`, `manual` |
| confidence | REAL | |

### `artist_tags` **(new)**
Genre and tag cache from free sources, used to set track styles.

| Column | Type | Notes |
|---|---|---|
| artist_key | TEXT | Artist slug |
| source | TEXT | `musicbrainz`, `ai`, `manual` |
| tag | TEXT | |
| weight | REAL | |
| PK | | (artist_key, source, tag) |

## Listening

### `plays` (append-only)

| Column | Type | Notes |
|---|---|---|
| play_id | TEXT PK | |
| track_id | TEXT FK, indexed | |
| platform | TEXT | `spotify`, `youtube`, `youtube_music`, `other` **(changed)** |
| source_type | TEXT | **(new)** Where this play came from |
| device_type | TEXT NULL | From the Spotify `platform` field |
| played_at_utc | TEXT, indexed | **Start** time |
| timestamp_precision | TEXT | **(new)** `second`, `minute` |
| ms_played | INTEGER NULL | **(changed)** null for YouTube |
| is_complete | INTEGER NULL | ≥ 30 s or ≥ 50 % of `duration_ms`; null if unknown |
| skipped | INTEGER NULL | **(new)** Spotify only |
| conn_country | TEXT NULL | **(new)** Spotify extended only |

Unique index on `(track_id, platform, played_at_utc)`. A cross-source duplicate check runs before insert (see ingestion).

## Love & curation

### `track_love`

| Column | Type | Notes |
|---|---|---|
| track_id | TEXT PK FK | |
| is_loved | INTEGER | Default 1 |
| loved_at_utc | TEXT | |
| source_of_love | TEXT | `manual`, `recurrence_proposed`, `excel_import` |
| legacy_appearance_count | INTEGER NULL | From Excel |
| legacy_diff_years | INTEGER NULL | From Excel |

### `love_proposals` **(new**, replaces `dismissed_proposal`**)**

| Column | Type | Notes |
|---|---|---|
| track_id | TEXT PK FK | |
| status | TEXT | `pending`, `accepted`, `snoozed`, `stats_only` |
| reason | TEXT | e.g. `8 plays across 3 months` |
| proposed_at_utc | TEXT | |
| snoozed_until_utc | TEXT NULL | |
| decided_at_utc | TEXT NULL | |

`stats_only` is permanent: the track is never proposed again unless you reset it.

## Memories

### `memories`

| Column | Type | Notes |
|---|---|---|
| memory_id | TEXT PK | |
| title | TEXT | |
| people_json | TEXT | JSON array of names |
| place | TEXT NULL | **(new)** Geographic location (in the vision, missing from the original schema) |
| period_label | TEXT NULL | e.g. "Berlin Trip 2022" |
| memory_date | TEXT NULL | **(new)** Optional approximate date |
| notes | TEXT | |
| created_at_utc / updated_at_utc | TEXT | |

### `track_memories`

| Column | Type |
|---|---|
| track_id | TEXT FK |
| memory_id | TEXT FK |
| PK | (track_id, memory_id) |

One memory → many tracks, one track → many memories.

## Playlists and versions

### `playlists`, `playlist_tracks`
The playlists you keep: a title, and songs in your order (`position`). Songs in a playlist are never cleaned away as orphans.

### `version_choices`
Versions of a song (live, acoustic, remix…) are recognised from titles each time and stored nowhere. This table only holds your corrections: `same_as` is the song this one is a version of; NULL means a song of its own, whatever its title says.

## Settings

### `settings` **(new)**
Key/value: `display_timezone`, `poll_interval_minutes` (60), `global_pause`, `proposal_min_plays` (8), `proposal_min_months` (2), and so on.
