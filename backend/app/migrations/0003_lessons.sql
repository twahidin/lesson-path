-- Schema v3: stored files, background jobs, and lessons (decks, slides, steps). Not shipped yet,
-- so Task 8 extends this file instead of adding a new one.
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

CREATE TABLE lessons (
    id         INTEGER PRIMARY KEY,
    teacher_id INTEGER NOT NULL REFERENCES teachers(id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX lessons_teacher ON lessons(teacher_id);

-- One PowerPoint per lesson. `decks.id` is AUTOINCREMENT so a conversion still running for a
-- deleted lesson can never write into a later deck that took its id.
--  `status` is what the teacher's page reads while a conversion runs.
CREATE TABLE decks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id   INTEGER NOT NULL UNIQUE REFERENCES lessons(id) ON DELETE CASCADE,
    source_sha  TEXT NOT NULL REFERENCES files(sha),
    status      TEXT NOT NULL CHECK (status IN ('converting', 'ready', 'failed')),
    error       TEXT,
    slide_count INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE TABLE slides (
    deck_id   INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    position  INTEGER NOT NULL,
    image_sha TEXT NOT NULL REFERENCES files(sha),
    thumb_sha TEXT NOT NULL REFERENCES files(sha),
    notes     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (deck_id, position)
);

CREATE TABLE steps (
    id            INTEGER PRIMARY KEY,
    lesson_id     INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
    position      INTEGER NOT NULL,
    type          TEXT NOT NULL,
    title         TEXT NOT NULL DEFAULT '',
    settings_json TEXT NOT NULL DEFAULT '{}',
    created_at    TEXT NOT NULL,
    UNIQUE (lesson_id, position)
);
