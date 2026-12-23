-- Song-level styles from MusicBrainz, offered to you when they differ from the artist's (vault/enrich.py).

-- Each important song looked up once. status: found | not_found | error (errors are retried).
CREATE TABLE track_style_check (
    track_id       TEXT PRIMARY KEY REFERENCES tracks(track_id),
    status         TEXT NOT NULL,
    mbid           TEXT,
    tags_json      TEXT,             -- [[tag, votes], ...] as MusicBrainz gave them
    fetched_at_utc TEXT NOT NULL
);

-- Proposals: this song's own styles. status: pending | accepted | dismissed
CREATE TABLE track_style_suggestions (
    track_id       TEXT PRIMARY KEY REFERENCES tracks(track_id),
    styles_json    TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pending',
    created_at_utc TEXT NOT NULL,
    decided_at_utc TEXT
);
