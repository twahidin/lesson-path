-- Schema v1: who can sign in. Timestamps are ISO-8601 UTC text from app.db.now(); the app
-- supplies every created_at, there are no column defaults for time. Booleans are INTEGER 0/1.

CREATE TABLE teachers (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

CREATE TABLE sessions (
    id         INTEGER PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    scope      TEXT NOT NULL CHECK (scope IN ('student','teacher')),
    subject_id INTEGER NOT NULL,            -- students.id or teachers.id by scope
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
