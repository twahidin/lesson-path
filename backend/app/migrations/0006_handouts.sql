-- Schema v6: a lesson's handout, read from the teacher's highlighted Word copy. Sections hold the
-- content as JSON blocks; a blank's answers live only in `blanks.answers_json`, never in a block.
-- Students' answers (`blank_answers`) reference a blank with no ON DELETE action: the service
-- refuses to delete an answered blank, and the key fails loudly if it ever doesn't. They go only
-- with their run or their student.
CREATE TABLE handouts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id   INTEGER NOT NULL UNIQUE REFERENCES lessons(id) ON DELETE CASCADE,
    source_sha  TEXT NOT NULL REFERENCES files(sha),
    filename    TEXT NOT NULL,
    version     INTEGER NOT NULL DEFAULT 1,
    next_run_id INTEGER NOT NULL,
    report_json TEXT NOT NULL DEFAULT '[]',
    updated_at  TEXT NOT NULL
);
CREATE TABLE handout_sections (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    handout_id  INTEGER NOT NULL REFERENCES handouts(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    heading     TEXT NOT NULL,
    blocks_json TEXT NOT NULL,
    slides_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE (handout_id, position)
);
CREATE TABLE blanks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    handout_id   INTEGER NOT NULL REFERENCES handouts(id) ON DELETE CASCADE,
    section_id   INTEGER NOT NULL REFERENCES handout_sections(id) ON DELETE CASCADE,
    answers_json TEXT NOT NULL DEFAULT '[]',
    match_case   INTEGER NOT NULL DEFAULT 0,
    code         INTEGER NOT NULL DEFAULT 0,
    before_text  TEXT NOT NULL DEFAULT '',
    after_text   TEXT NOT NULL DEFAULT ''
);
CREATE TABLE blank_answers (   -- no ON DELETE on blank_id: an answered blank is never deleted
    run_id     INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    blank_id   INTEGER NOT NULL REFERENCES blanks(id),
    value      TEXT NOT NULL,
    client     TEXT NOT NULL,       -- the tab that wrote it; `seq` is compared only within one tab
    seq        INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, student_id, blank_id)
);
CREATE INDEX blank_answers_blank ON blank_answers(blank_id);
ALTER TABLE runs ADD COLUMN answers_released_at TEXT;
