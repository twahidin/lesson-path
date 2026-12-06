-- Schema v8: find students' work by step and by student without scanning it all. Removing a
-- step checks the keys from `interactive_events` and `step_states` to it; removing a student
-- cascades into those and `blank_answers`; a lesson edit asks which steps hold work. Each of those
-- led with a column no index started with (0007's events index starts with run_id), so each
-- scanned every row inside the write lock.
CREATE INDEX interactive_events_step_id ON interactive_events(step_id);
CREATE INDEX interactive_events_student_id ON interactive_events(student_id);
CREATE INDEX step_states_step_id ON step_states(step_id);
CREATE INDEX step_states_student_id ON step_states(student_id);
CREATE INDEX blank_answers_student_id ON blank_answers(student_id);
