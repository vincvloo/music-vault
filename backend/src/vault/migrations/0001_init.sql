-- Music Vault initial schema. See docs/schema.md.

CREATE TABLE sync_sources (
    source_type            TEXT PRIMARY KEY,
    enabled                INTEGER NOT NULL DEFAULT 1,
    paused                 INTEGER NOT NULL DEFAULT 0,
    last_success_at_utc    TEXT,
    last_event_at_utc      TEXT,
    next_allowed_at_utc    TEXT,
    consent_expires_at_utc TEXT,
    last_error             TEXT
);

CREATE TABLE sync_runs (
    run_id             TEXT PRIMARY KEY,
    source_type        TEXT NOT NULL,
    trigger            TEXT NOT NULL,
    started_at_utc     TEXT NOT NULL,
    finished_at_utc    TEXT,
    status             TEXT NOT NULL DEFAULT 'running',
    records_in         INTEGER NOT NULL DEFAULT 0,
    plays_added        INTEGER NOT NULL DEFAULT 0,
    duplicates_skipped INTEGER NOT NULL DEFAULT 0,
    gap_detected       INTEGER NOT NULL DEFAULT 0,
    notes              TEXT
);

CREATE TABLE tracks (
    track_id                 TEXT PRIMARY KEY,
    title                    TEXT NOT NULL,
    artist                   TEXT NOT NULL,
    album                    TEXT,
    canonical_key            TEXT NOT NULL UNIQUE,
    duration_ms              INTEGER,
    release_year             INTEGER,
    spotify_uri              TEXT,
    youtube_video_id         TEXT,
    musicbrainz_recording_id TEXT,
    isrc                     TEXT,
    search_fallback          TEXT NOT NULL,
    primary_style            TEXT,
    secondary_styles_json    TEXT NOT NULL DEFAULT '[]',
    style_source             TEXT NOT NULL DEFAULT 'unclassified',
    created_at_utc           TEXT NOT NULL
);
CREATE INDEX idx_tracks_artist ON tracks(artist);

CREATE TABLE track_aliases (
    alias_key    TEXT PRIMARY KEY,
    track_id     TEXT NOT NULL REFERENCES tracks(track_id) ON DELETE CASCADE,
    match_method TEXT NOT NULL,
    confidence   REAL NOT NULL
);
CREATE INDEX idx_aliases_track ON track_aliases(track_id);

CREATE TABLE artist_tags (
    artist_key TEXT NOT NULL,
    source     TEXT NOT NULL,
    tag        TEXT NOT NULL,
    weight     REAL NOT NULL DEFAULT 1,
    PRIMARY KEY (artist_key, source, tag)
);

CREATE TABLE plays (
    play_id             TEXT PRIMARY KEY,
    track_id            TEXT NOT NULL REFERENCES tracks(track_id),
    platform            TEXT NOT NULL,
    source_type         TEXT NOT NULL,
    device_type         TEXT,
    played_at_utc       TEXT NOT NULL,
    timestamp_precision TEXT NOT NULL DEFAULT 'second',
    ms_played           INTEGER,
    is_complete         INTEGER,
    skipped             INTEGER,
    conn_country        TEXT
);
CREATE INDEX idx_plays_track ON plays(track_id);
CREATE INDEX idx_plays_time ON plays(played_at_utc);
CREATE UNIQUE INDEX idx_plays_unique ON plays(track_id, platform, played_at_utc);

CREATE TABLE staging_raw (
    staging_id        TEXT PRIMARY KEY,
    source_type       TEXT NOT NULL,
    source_event_key  TEXT NOT NULL UNIQUE,
    import_batch_id   TEXT REFERENCES sync_runs(run_id),
    payload_json      TEXT NOT NULL,
    ingested_at_utc   TEXT NOT NULL,
    processing_status TEXT NOT NULL DEFAULT 'pending',
    confidence_score  REAL,
    play_id           TEXT REFERENCES plays(play_id),
    candidate_track_id TEXT REFERENCES tracks(track_id)
);
CREATE INDEX idx_staging_status ON staging_raw(processing_status);

CREATE TABLE track_love (
    track_id                TEXT PRIMARY KEY REFERENCES tracks(track_id),
    is_loved                INTEGER NOT NULL DEFAULT 1,
    loved_at_utc            TEXT NOT NULL,
    source_of_love          TEXT NOT NULL,
    legacy_appearance_count INTEGER,
    legacy_diff_years       INTEGER
);

CREATE TABLE love_proposals (
    track_id          TEXT PRIMARY KEY REFERENCES tracks(track_id),
    status            TEXT NOT NULL DEFAULT 'pending',
    reason            TEXT NOT NULL,
    proposed_at_utc   TEXT NOT NULL,
    snoozed_until_utc TEXT,
    decided_at_utc    TEXT
);

CREATE TABLE memories (
    memory_id      TEXT PRIMARY KEY,
    title          TEXT NOT NULL,
    people_json    TEXT NOT NULL DEFAULT '[]',
    place          TEXT,
    period_label   TEXT,
    memory_date    TEXT,
    notes          TEXT NOT NULL DEFAULT '',
    created_at_utc TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE track_memories (
    track_id  TEXT NOT NULL REFERENCES tracks(track_id) ON DELETE CASCADE,
    memory_id TEXT NOT NULL REFERENCES memories(memory_id) ON DELETE CASCADE,
    PRIMARY KEY (track_id, memory_id)
);
CREATE INDEX idx_track_memories_memory ON track_memories(memory_id);

CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

INSERT INTO settings(key, value) VALUES
    ('display_timezone', 'UTC'),
    ('poll_interval_minutes', '60'),
    ('global_pause', '0'),
    ('ai_provider', 'ollama'),
    ('proposal_min_plays', '8'),
    ('proposal_min_months', '2'),
    ('snooze_days', '30');
