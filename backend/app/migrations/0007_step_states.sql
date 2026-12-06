-- Schema v7: an interactive step's per-student state and the events its page reports.
-- Students' work references a step with no ON DELETE action: the service refuses to remove a
-- step that holds work (or change its type), and the key fails loudly if it ever doesn't. Work
-- goes only with its run or its student.
CREATE TABLE step_states (       -- no ON DELETE on step_id: a step with work is never deleted
    run_id         INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    student_id     INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    step_id        INTEGER NOT NULL REFERENCES steps(id),
    state_json     TEXT,
    progress       REAL,
    score          REAL,
    max_score      REAL,
    completed_at   TEXT,
    events         INTEGER NOT NULL DEFAULT 0,
    dropped_events INTEGER NOT NULL DEFAULT 0,
    seconds        INTEGER NOT NULL DEFAULT 0,  -- time on screen, so a call-less page shows time spent
    updated_at     TEXT NOT NULL,
    PRIMARY KEY (run_id, student_id, step_id)
);
CREATE TABLE interactive_events (
    id         INTEGER PRIMARY KEY,
    run_id     INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    step_id    INTEGER NOT NULL REFERENCES steps(id),
    name       TEXT NOT NULL,
    data_json  TEXT NOT NULL,
    at         TEXT NOT NULL
);
CREATE INDEX interactive_events_step ON interactive_events(run_id, step_id, student_id, id);
