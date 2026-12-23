-- Several styles per song and per artist, grouped into genres (see vault/styles.py).

-- Styles you gave one song (otherwise a song has its artist's styles).
CREATE TABLE track_styles (
    track_id  TEXT NOT NULL REFERENCES tracks(track_id),
    style     TEXT NOT NULL,
    position  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (track_id, style)
);

-- Styles you moved to another genre (otherwise the genre is automatic).
CREATE TABLE style_genres (
    style_key TEXT PRIMARY KEY,
    style     TEXT NOT NULL,
    genre     TEXT NOT NULL
);

-- The song's genres, main first (tracks.primary_style is the main genre).
ALTER TABLE tracks ADD COLUMN genres_json TEXT;

-- A style picked by hand on a song before this change becomes that song's own style.
INSERT OR IGNORE INTO track_styles(track_id, style)
    SELECT track_id, primary_style FROM tracks WHERE style_source = 'manual' AND primary_style IS NOT NULL;
