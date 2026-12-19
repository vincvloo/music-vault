-- Length of each YouTube video, from the YouTube Data API. duration_ms is NULL when the
-- video is private, deleted or a live stream (fetched once, not retried).
CREATE TABLE video_durations (
    video_id       TEXT PRIMARY KEY,
    duration_ms    INTEGER,
    fetched_at_utc TEXT NOT NULL
);

-- Estimated listening time for plays without a real one (YouTube): the video length,
-- cut short when the next video or song started earlier. See vault/listening.py.
ALTER TABLE plays ADD COLUMN ms_estimated INTEGER;
