-- Eras you named. Naming one fixes its months; end_month is NULL while it's still going on.
CREATE TABLE era_names (
    start_month     TEXT PRIMARY KEY,       -- YYYY-MM
    end_month       TEXT,
    title           TEXT NOT NULL,
    updated_at_utc  TEXT NOT NULL
);

-- When a memory happened, when you only know the month.
ALTER TABLE memories ADD COLUMN month TEXT;

-- Moments the vault asked you about, so none comes back: answered (memory_id) or skipped.
CREATE TABLE moment_answers (
    moment_key      TEXT PRIMARY KEY,
    memory_id       TEXT REFERENCES memories(memory_id) ON DELETE SET NULL,
    answered_at_utc TEXT NOT NULL
);
