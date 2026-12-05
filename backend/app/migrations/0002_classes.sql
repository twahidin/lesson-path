-- Schema v2: classes and their rosters. `name_key` is the student's name case-folded (`names.key`),
-- which makes names unique per class regardless of case. `students.id` is AUTOINCREMENT so a
-- deleted student's id is never handed to the next one: a token still held for it opens nothing. PINs are plain text on purpose (see the
-- global constraints).

CREATE TABLE classes (
    id         INTEGER PRIMARY KEY,
    teacher_id INTEGER NOT NULL REFERENCES teachers(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    code       TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE INDEX classes_teacher ON classes(teacher_id);

CREATE TABLE students (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    class_id     INTEGER NOT NULL REFERENCES classes(id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    name_key     TEXT NOT NULL,
    student_ref  TEXT NOT NULL DEFAULT '',
    pin          TEXT NOT NULL,
    failed_pins  INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    created_at   TEXT NOT NULL,
    UNIQUE (class_id, name_key)
);
