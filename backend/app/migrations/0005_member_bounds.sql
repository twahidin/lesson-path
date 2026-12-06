-- Schema v5: the stretch a student's saved `position` belongs to. A position is only meaningful
-- for the stretch it was saved under (`last + 1` in one stretch can be a real step of another),
-- so it is kept with that stretch's first and last step and used only when they match. Rows saved
-- before this migration have NULL bounds and read as "some other stretch".
ALTER TABLE run_members ADD COLUMN position_first INTEGER;
ALTER TABLE run_members ADD COLUMN position_last INTEGER;
