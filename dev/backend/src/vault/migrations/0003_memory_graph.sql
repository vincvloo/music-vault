-- What a memory is about. People are never "part of" anything: their places are
-- computed from the songs they share with them.
ALTER TABLE memories ADD COLUMN kind TEXT NOT NULL DEFAULT 'other';  -- place | person | event | period | other

-- "child is part of parent" (Lofoten -> Norway). Songs of a child count for its parents.
-- A memory may have several parents; cycles are refused by the code.
CREATE TABLE memory_links (
    parent_id TEXT NOT NULL REFERENCES memories(memory_id) ON DELETE CASCADE,
    child_id  TEXT NOT NULL REFERENCES memories(memory_id) ON DELETE CASCADE,
    PRIMARY KEY (parent_id, child_id),
    CHECK (parent_id <> child_id)
);
CREATE INDEX idx_memory_links_child ON memory_links(child_id);

-- Grouping suggestions the user ignored, so they are not proposed again.
CREATE TABLE memory_link_dismissed (
    parent_id TEXT NOT NULL REFERENCES memories(memory_id) ON DELETE CASCADE,
    child_id  TEXT NOT NULL REFERENCES memories(memory_id) ON DELETE CASCADE,
    PRIMARY KEY (parent_id, child_id)
);
