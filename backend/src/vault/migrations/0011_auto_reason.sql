-- Why a video was imported without you deciding: 'music_category' = YouTube files it under
-- Music. Lets Review list those channels so a wrong one can be removed.
ALTER TABLE staging_raw ADD COLUMN auto_reason TEXT;
