-- Finding a play's import row (to take it out, or to know its YouTube channel) was a full scan.
CREATE INDEX idx_staging_play ON staging_raw(play_id);

-- Your answer for artists listed as "maybe not music", so they leave that list.
CREATE TABLE music_checks (
    artist_key      TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    decision        TEXT NOT NULL,          -- music | not_music
    plays_removed   INTEGER NOT NULL DEFAULT 0,
    decided_at_utc  TEXT NOT NULL
);
