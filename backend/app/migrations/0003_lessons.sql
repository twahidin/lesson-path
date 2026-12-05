-- Schema v3: stored files and background jobs (Task 8 adds the lesson tables to this file).
-- A file is content-addressed: its id is the SHA-256 of its bytes, which live on disk under
-- `files_dir`; the row records only the type to serve it with.

CREATE TABLE files (
    sha        TEXT PRIMARY KEY,
    mime       TEXT NOT NULL,
    size       INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE jobs (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,
    subject_id  INTEGER NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed')),
    error       TEXT,
    created_at  TEXT NOT NULL,
    started_at  TEXT,
    finished_at TEXT
);
CREATE INDEX jobs_subject ON jobs(kind, subject_id, status);
