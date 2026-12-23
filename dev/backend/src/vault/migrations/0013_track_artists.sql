-- Featured / collaborating artists of a track (the main artist stays in tracks.artist).
-- artist_compact groups spellings of one artist: "OrelSan", "Orelsan", "@ElectricCallboy" and
-- "Electric Callboy" share one key (lower case, letters and digits only, no leading "the").
CREATE TABLE track_artists (
    track_id       TEXT NOT NULL REFERENCES tracks(track_id),
    artist         TEXT NOT NULL,
    artist_compact TEXT NOT NULL,
    PRIMARY KEY (track_id, artist_compact)
);
CREATE INDEX idx_track_artists_compact ON track_artists(artist_compact);
