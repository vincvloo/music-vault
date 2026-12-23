-- "Not music" channels are now remembered (setting youtube_channel_blocklist) and their videos get
-- their own status, so the choice can be undone. Earlier "Not music" decisions are carried over.
UPDATE staging_raw SET processing_status = 'ignored_channel'
 WHERE processing_status = 'ignored' AND candidate_track_id IS NULL
   AND source_type IN ('youtube_takeout', 'youtube_portability');

INSERT OR IGNORE INTO settings(key, value)
SELECT 'youtube_channel_blocklist', json_group_array(channel) FROM (
    SELECT DISTINCT json_extract(payload_json, '$.subtitles[0].name') AS channel FROM staging_raw
     WHERE processing_status = 'ignored_channel' AND json_extract(payload_json, '$.subtitles[0].name') IS NOT NULL
     ORDER BY channel);
