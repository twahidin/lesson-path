/** Shapes the backend sends, field for field (`backend/app/api/teacher/`). */

/** `GET /api/teacher/me`. */
export interface TeacherMe {
  id: number
  username: string
  is_admin: boolean
}

/** A row of `GET /api/teacher/accounts` (admin only). */
export interface TeacherAccount {
  id: number
  username: string
  is_admin: boolean
  created_at: string
}

/** A row of `GET /api/teacher/classes`. */
export interface ClassSummary {
  id: number
  name: string
  code: string
  student_count: number
}

/** A student as the teacher sees them. `locked` is decided by the server against its clock;
 *  `locked_until` can be a stale timestamp and must not be read as the lock state. */
export interface StudentRow {
  id: number
  name: string
  student_ref: string
  pin: string
  locked_until: string | null
  locked: boolean
}

/** `GET /api/teacher/classes/{cid}`. */
export interface ClassDetail {
  id: number
  name: string
  code: string
  students: StudentRow[]
}

/** A row of `GET /api/teacher/lessons`. */
export interface LessonSummary {
  id: number
  title: string
  updated_at: string
  step_count: number
  deck_status: DeckStatus | null
}

export type DeckStatus = 'converting' | 'ready' | 'failed'

/** One slide of a deck. `position` is 1-based; `image` and `thumb` are server paths
 *  (`/api/files/<sha>`) to prefix with `BASE`. */
export interface DeckSlide {
  position: number
  image: string
  thumb: string
  notes: string
}

export interface DeckView {
  status: DeckStatus
  error: string | null
  slide_count: number
  slides: DeckSlide[]
}

/** A step as the server stores it. `settings` is the module's own shape (slides: `{first, last}`,
 *  1-based and inclusive). */
export interface Step {
  id: number
  position: number
  type: string
  title: string
  settings: unknown
}

/** `GET /api/teacher/lessons/{lid}`. */
export interface LessonDetail {
  id: number
  title: string
  deck: DeckView | null
  steps: Step[]
  problems: string[]
  module_types: { type: string; label: string }[]
}

/** What `PUT /steps` accepts for one step (`id` is kept for a step that already exists). */
export interface StepInput {
  id?: number
  type: string
  title: string
  settings: unknown
}

/** The minimal run snapshot the module views take (Tasks 10 and 11 complete it).
 *  `current_slide` is a 0-based index into `slides`. */
export interface RunSnapshot {
  id: number
  rev: number
  status: string
  title: string
  current_step: number
  current_slide: number
  stretch: { first: number; last: number } | null
  timer: { ends_at: string; label: string } | null
  steps: Step[]
  slides: { image: string; thumb: string }[]
}

/** What the student's own row in the run holds (`GET /api/student/state`, `POST /move`).
 *  `position` is a 0-based step position, or null before the student has moved in a stretch;
 *  `last + 1` of the open stretch means done. */
export interface MemberSnapshot {
  rev: number
  position: number | null
  opened: number[]
}

/** `GET /api/student/state`: `run` and `me` ride along only when their rev moved. */
export interface StudentState {
  server_time: string
  class_name: string
  run_id: number | null
  run?: RunSnapshot
  me?: MemberSnapshot
}
