-- YouTube's own category for each video (10 = Music), fetched with the video length at no extra
-- quota cost. Used to sort videos YouTube files under Music or clearly non-music categories.
-- Rows fetched before this have has_category = 0 and are looked up again once.
ALTER TABLE video_durations ADD COLUMN category_id INTEGER;
ALTER TABLE video_durations ADD COLUMN has_category INTEGER NOT NULL DEFAULT 0;
