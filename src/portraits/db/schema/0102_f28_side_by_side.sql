-- F-28: the side-by-side's items (AC-07, TRI-09): one row per input compared, both answers
CREATE TABLE IF NOT EXISTS side_by_side_items (
    item_id      INTEGER PRIMARY KEY,
    trial_run_id TEXT NOT NULL REFERENCES trial_runs (trial_run_id),
    step         TEXT NOT NULL,
    input        TEXT NOT NULL,
    local_answer TEXT,
    cloud_answer TEXT,
    agree        INTEGER,
    created      TEXT
);
CREATE INDEX IF NOT EXISTS side_by_side_items_run ON side_by_side_items (trial_run_id, step);
