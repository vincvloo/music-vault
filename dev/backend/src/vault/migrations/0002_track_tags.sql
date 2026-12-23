-- Free-form labels on a track: the language it's sung in, playlists, chord progressions, ...
-- kind: 'language' | 'playlist' | 'chords'
CREATE TABLE track_tags (
    track_id TEXT NOT NULL REFERENCES tracks(track_id) ON DELETE CASCADE,
    kind     TEXT NOT NULL,
    value    TEXT NOT NULL,
    source   TEXT NOT NULL DEFAULT 'manual',
    PRIMARY KEY (track_id, kind, value)
);
CREATE INDEX idx_track_tags_kind ON track_tags(kind, value);
