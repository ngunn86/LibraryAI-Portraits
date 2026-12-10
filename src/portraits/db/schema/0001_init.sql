-- 0001: the tool's records (T-07 and its additions; architecture.md, Database).
-- Additive from the first install: later migrations add tables and columns, never drop or rename.
-- Text is TEXT, JSON is TEXT holding JSON, times are ISO 8601 TEXT, flags are INTEGER 0/1.

CREATE TABLE teachers (
    teacher_id   TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    aliases      TEXT NOT NULL DEFAULT '[]',
    born         INTEGER,
    died         INTEGER,
    wikidata_qid TEXT,
    lcnaf_id     TEXT,
    ids_from     TEXT,
    dates_from   TEXT,
    key_works    TEXT NOT NULL DEFAULT '[]',
    suggestion   TEXT,
    list_row     TEXT,
    on_list      INTEGER NOT NULL DEFAULT 1,
    first_seen   TEXT,
    last_seen    TEXT
);

CREATE TABLE runs (
    run_id     INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL DEFAULT 'run',
    started_by TEXT,
    started    TEXT,
    ended      TEXT,
    counts     TEXT,
    errors     TEXT,
    stopped_by TEXT,
    report     TEXT
);

CREATE TABLE photographs (
    photograph_id    TEXT PRIMARY KEY,
    teacher_id       TEXT NOT NULL REFERENCES teachers (teacher_id),
    set_aside_reason TEXT,
    set_aside_at     TEXT,
    set_aside_run_id INTEGER,
    created          TEXT
);

-- the rights log (SRC-12): never deleted
CREATE TABLE candidates (
    candidate_id    TEXT PRIMARY KEY,
    teacher_id      TEXT NOT NULL REFERENCES teachers (teacher_id),
    photograph_id   TEXT REFERENCES photographs (photograph_id),
    source          TEXT NOT NULL,
    source_id       TEXT,
    item_url        TEXT,
    file_url        TEXT,
    title           TEXT,
    creator         TEXT,
    date            TEXT,
    licence         TEXT,
    licence_kind    TEXT,
    licence_url     TEXT,
    licence_tier    INTEGER,
    credit          TEXT,
    matched_by      TEXT,
    matched_to      TEXT,
    match_evidence  TEXT,
    rights_evidence TEXT,
    verdict         TEXT,
    verdict_reason  TEXT,
    raw_record      TEXT,
    preview_url     TEXT,
    preview_sha256  TEXT,
    width           INTEGER,
    height          INTEGER,
    format          TEXT,
    sha256          TEXT,
    dhash           TEXT,
    features        BLOB,
    precheck        TEXT,
    outcome         TEXT,
    outcome_reason  TEXT,
    first_seen      TEXT,
    last_checked    TEXT
);
CREATE INDEX candidates_teacher ON candidates (teacher_id);

CREATE TABLE portraits (
    portrait_id      TEXT PRIMARY KEY,
    teacher_id       TEXT NOT NULL REFERENCES teachers (teacher_id),
    photograph_id    TEXT REFERENCES photographs (photograph_id),
    candidate_id     TEXT REFERENCES candidates (candidate_id),
    status           TEXT NOT NULL DEFAULT 'making',
    main             INTEGER NOT NULL DEFAULT 0,
    replaces         TEXT,
    replaced_by      TEXT,
    replaces_waiting TEXT,
    request_id       TEXT,
    approx_date      TEXT,
    best_known       TEXT,
    recipe_version   TEXT,
    recipe_hash      TEXT,
    attempt          INTEGER NOT NULL DEFAULT 0,
    enhanced_used    INTEGER NOT NULL DEFAULT 0,
    made_with        TEXT,
    checks           TEXT,
    created          TEXT,
    updated          TEXT
);
CREATE INDEX portraits_teacher ON portraits (teacher_id);

CREATE TABLE files (
    portrait_id  TEXT NOT NULL REFERENCES portraits (portrait_id),
    kind         TEXT NOT NULL,
    key          TEXT NOT NULL,
    bytes        INTEGER,
    width        INTEGER,
    height       INTEGER,
    format       TEXT,
    sha256       TEXT,
    licence      TEXT,
    licence_kind TEXT,
    licence_url  TEXT,
    credit       TEXT,
    created      TEXT,
    UNIQUE (portrait_id, kind)
);

-- the history (D-42): append-only
CREATE TABLE portrait_events (
    event_id    INTEGER PRIMARY KEY,
    portrait_id TEXT NOT NULL,
    event       TEXT NOT NULL,
    detail      TEXT,
    actor       TEXT NOT NULL DEFAULT 'tool',
    at          TEXT
);
CREATE INDEX portrait_events_portrait ON portrait_events (portrait_id);

-- the library's decisions (OUT-16): append-only; the item id makes a repeat a no-op (IN-08).
-- portrait_id and teacher_id are not foreign keys: an unknown one is stored, then judged.
CREATE TABLE library_decisions (
    decision_id TEXT PRIMARY KEY,
    portrait_id TEXT,
    teacher_id  TEXT,
    kind        TEXT NOT NULL,
    reason      TEXT,
    note        TEXT,
    field       TEXT,
    value       TEXT,
    decided_by  TEXT,
    payload     TEXT,
    status      TEXT,
    at          TEXT,
    received_at TEXT
);

-- the library's asks (IN-06), as above
CREATE TABLE requests (
    request_id         TEXT PRIMARY KEY,
    teacher_id         TEXT,
    portrait_id        TEXT,
    kind               TEXT NOT NULL,
    note               TEXT,
    link               TEXT,
    status             TEXT NOT NULL DEFAULT 'queued',
    refused_reason     TEXT,
    result_portrait_id TEXT,
    payload            TEXT,
    received_at        TEXT,
    updated            TEXT
);

-- what needs the library, in order (read by F-58 from deliver_cursor)
CREATE TABLE changes (
    change_id   INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,
    teacher_id  TEXT,
    portrait_id TEXT,
    item_id     TEXT,
    at          TEXT
);

-- one line per model call (RUN-04, RUN-15)
CREATE TABLE spend (
    spend_id       INTEGER PRIMARY KEY,
    run_id         INTEGER,
    teacher_id     TEXT,
    candidate_id   TEXT,
    portrait_id    TEXT,
    step           TEXT NOT NULL,
    model          TEXT,
    route          TEXT NOT NULL DEFAULT 'local',
    dollars        REAL NOT NULL DEFAULT 0,
    worker_seconds REAL NOT NULL DEFAULT 0,
    budget         TEXT NOT NULL DEFAULT 'regular',
    estimated      INTEGER NOT NULL DEFAULT 0,
    at             TEXT
);
CREATE INDEX spend_budget_at ON spend (budget, at);

-- the queue (RUN-03)
CREATE TABLE jobs (
    job_id       INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL,
    params       TEXT NOT NULL DEFAULT '{}',
    priority     INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'queued',
    worker       TEXT,
    step         TEXT,
    heartbeat_at TEXT,
    error        TEXT,
    created      TEXT
);
CREATE INDEX jobs_claim ON jobs (status, priority DESC, job_id);

-- the step cache (RUN-03): never keyed on the recipe version
CREATE TABLE step_cache (
    key     TEXT PRIMARY KEY,
    value   TEXT NOT NULL,
    created TEXT
);

-- each package `<portrait_id>-v<N>` or answer made (OUT-15); F-58 adds columns
CREATE TABLE packages (
    package     TEXT PRIMARY KEY,
    kind        TEXT NOT NULL DEFAULT 'package',
    teacher_id  TEXT,
    portrait_id TEXT,
    item_id     TEXT,
    supersedes  TEXT,
    made        TEXT
);

-- the trial (TRI-09): never written into portraits, candidates, changes or packages
CREATE TABLE trial_runs (
    trial_run_id TEXT PRIMARY KEY,
    kind         TEXT NOT NULL DEFAULT 'trial',
    label        TEXT,
    started      TEXT,
    ended        TEXT
);

CREATE TABLE trial_items (
    trial_item_id  INTEGER PRIMARY KEY,
    trial_run_id   TEXT NOT NULL REFERENCES trial_runs (trial_run_id),
    kind           TEXT,
    label          TEXT,
    is_example     INTEGER NOT NULL DEFAULT 0,
    step           TEXT,
    route          TEXT,
    model          TEXT,
    blend          REAL,
    scores         TEXT,
    dollars        REAL NOT NULL DEFAULT 0,
    worker_seconds REAL NOT NULL DEFAULT 0,
    created        TEXT
);

-- small stored values (RUN-04, OUT-15, OUT-16)
CREATE TABLE app_settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
INSERT INTO app_settings (key, value) VALUES ('first_pass_state', 'not_started');
