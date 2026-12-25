-- Playlists you keep, and your own say on which songs are versions of each other.
CREATE TABLE playlists (
    playlist_id     TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    created_at_utc  TEXT NOT NULL,
    updated_at_utc  TEXT NOT NULL
);

CREATE TABLE playlist_tracks (
    playlist_id  TEXT NOT NULL REFERENCES playlists(playlist_id) ON DELETE CASCADE,
    track_id     TEXT NOT NULL REFERENCES tracks(track_id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    PRIMARY KEY (playlist_id, track_id)
);
CREATE INDEX idx_playlist_tracks_track ON playlist_tracks(track_id);

-- same_as: a song this one is a version of; NULL: a song of its own, whatever its title says.
CREATE TABLE version_choices (
    track_id  TEXT PRIMARY KEY REFERENCES tracks(track_id) ON DELETE CASCADE,
    same_as   TEXT REFERENCES tracks(track_id) ON DELETE CASCADE
);
