-- Where each release year comes from, so a better source can replace a weaker one:
-- manual > excel > musicbrainz (earliest release) > youtube (the "Released on" line of
-- YouTube Music tracks, which may be a later reissue). Years known before this: 'known'.
ALTER TABLE tracks ADD COLUMN release_year_source TEXT;
UPDATE tracks SET release_year_source = 'known' WHERE release_year IS NOT NULL;

-- Release year read from a video's description, fetched once more for that.
ALTER TABLE video_durations ADD COLUMN released_year INTEGER;
ALTER TABLE video_durations ADD COLUMN has_release INTEGER NOT NULL DEFAULT 0;
