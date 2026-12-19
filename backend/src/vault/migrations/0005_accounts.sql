-- Which account an export came from (e.g. two Google accounts). Chosen when importing,
-- "Main" by default; every play keeps the account of the import that created it.
ALTER TABLE sync_runs ADD COLUMN account TEXT;
ALTER TABLE plays ADD COLUMN account TEXT;
UPDATE sync_runs SET account = 'Main' WHERE source_type <> 'excel_legacy';
UPDATE plays SET account = 'Main';
CREATE INDEX idx_plays_account ON plays(account);
