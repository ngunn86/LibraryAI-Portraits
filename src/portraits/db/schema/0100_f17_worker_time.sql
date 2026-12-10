-- F-17: the time ledger: each model call's seconds on the worker card or in the cloud (RUN-04, RUN-15)
CREATE TABLE IF NOT EXISTS worker_time (
    time_id    INTEGER PRIMARY KEY,
    run_id     INTEGER,
    teacher_id TEXT,
    step       TEXT NOT NULL,
    backend    TEXT NOT NULL,
    model      TEXT,
    seconds    REAL NOT NULL DEFAULT 0,
    at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS worker_time_run ON worker_time (run_id, backend);
