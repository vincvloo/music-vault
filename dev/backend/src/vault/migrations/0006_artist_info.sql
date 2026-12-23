-- What MusicBrainz knows about each artist (looked up once; see vault/enrich.py).
-- status: found | not_found | ambiguous | error (errors are retried on the next run)
CREATE TABLE artist_info (
    artist_key     TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    status         TEXT NOT NULL,
    mbid           TEXT,
    mb_name        TEXT,
    country        TEXT,            -- ISO 3166-1 alpha-2, e.g. 'BE'
    area           TEXT,
    mb_type        TEXT,            -- Person | Group | ...
    disambiguation TEXT,
    fetched_at_utc TEXT NOT NULL
);

-- The artist's country, copied onto each track so lists and charts can use it directly.
ALTER TABLE tracks ADD COLUMN country TEXT;
