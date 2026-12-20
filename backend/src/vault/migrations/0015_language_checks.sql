-- Songs whose language Gemini was asked about, so none is asked twice (language NULL: it didn't know).
-- A language found is stored as a track_tags row (kind 'language', source 'ai'); your sheet's and
-- your own language tags are never overwritten.
CREATE TABLE language_checks (
    track_id        TEXT PRIMARY KEY REFERENCES tracks(track_id) ON DELETE CASCADE,
    language        TEXT,
    model           TEXT,
    checked_at_utc  TEXT NOT NULL
);
