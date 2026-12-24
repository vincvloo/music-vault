-- Time capsules: a message to yourself and what you were listening to, sealed until a date.
CREATE TABLE capsules (
    capsule_id      TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    message         TEXT NOT NULL DEFAULT '',
    opens_on        TEXT NOT NULL,          -- YYYY-MM-DD
    snapshot_json   TEXT NOT NULL,          -- songs, artists and genres of the 30 days before
    created_at_utc  TEXT NOT NULL,
    opened_at_utc   TEXT
);
