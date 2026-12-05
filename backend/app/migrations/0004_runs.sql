-- Schema v4: runs. A run is one class doing one lesson. `current_step` is a 0-based step
-- position and `current_slide` a 0-based index into the lesson's deck. `stretch_first` /
-- `stretch_last` are step positions while a stretch is open and are cleared (NULL) when it
-- closes; students' positions (below) are what is kept across stretches. `rev` is bumped by
-- every write; polls are cached by it.
CREATE TABLE runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson_id     INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
    class_id      INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    status        TEXT NOT NULL CHECK (status IN ('live', 'ended')),
    current_step  INTEGER NOT NULL DEFAULT 0,
    current_slide INTEGER NOT NULL DEFAULT 0,
    stretch_first INTEGER,
    stretch_last  INTEGER,
    timer_ends_at TEXT,
    timer_label   TEXT,
    rev           INTEGER NOT NULL DEFAULT 0,
    started_at    TEXT NOT NULL,
    ended_at      TEXT
);
CREATE INDEX runs_lesson ON runs(lesson_id);
CREATE INDEX runs_class ON runs(class_id);
CREATE UNIQUE INDEX one_live_run_per_class ON runs(class_id) WHERE status = 'live';

-- A student's place in a run. `position` is their own step inside an open stretch (NULL until
-- they move; `last + 1` means done) and is kept when the stretch closes and reopens. `rev`
-- moves only when `position` or `opened_json` does, so a heartbeat never invalidates a poll.
CREATE TABLE run_members (
    run_id           INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    student_id       INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    position         INTEGER,
    opened_json      TEXT NOT NULL DEFAULT '[]',
    rev              INTEGER NOT NULL DEFAULT 0,
    joined_at        TEXT NOT NULL,
    last_seen_at     TEXT NOT NULL,
    last_activity_at TEXT,
    PRIMARY KEY (run_id, student_id)
);
CREATE INDEX run_members_student ON run_members(student_id);
