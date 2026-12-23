-- Styles the AI (Gemini) suggests for artists MusicBrainz can't place. You accept or reject each:
-- accepting writes them as artist_tags source 'ai', the lowest source in decision D7.
CREATE TABLE ai_style_suggestions (
    artist_key      TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    styles_json     TEXT NOT NULL,          -- [] when the AI doesn't know the artist
    not_music       INTEGER NOT NULL DEFAULT 0,   -- the AI thinks it's a YouTube channel, not music
    model           TEXT,
    status          TEXT NOT NULL DEFAULT 'pending',   -- pending | accepted | rejected
    created_at_utc  TEXT NOT NULL,
    decided_at_utc  TEXT
);
