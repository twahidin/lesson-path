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
  /** The class's live run, or null. */
  live_run_id: number | null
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

import type { HandoutSummary } from '../features/handout/types'

/** `GET /api/teacher/lessons/{lid}`. */
export interface LessonDetail {
  id: number
  title: string
  deck: DeckView | null
  steps: Step[]
  problems: string[]
  module_types: { type: string; label: string }[]
  handout: HandoutSummary | null
}

/** What `PUT /steps` accepts for one step (`id` is kept for a step that already exists). */
export interface StepInput {
  id?: number
  type: string
  title: string
  settings: unknown
}

/** The minimal run snapshot the module views take (Tasks 10 and 11 complete it).
 *  `current_slide` is a 0-based index into `slides`. `handout` is null when the lesson has none;
 *  its `version` moves whenever the teacher changes it. A snapshot never carries an answer. */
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
  handout: { version: number } | null
  answers_released: boolean
}

/** What the student's own row in the run holds (`GET /api/student/state`, `POST /move`).
 *  `position` is a 0-based step position, or null before the student has moved in a stretch;
 *  `last + 1` of the open stretch means done. `bounds` is the `[first, last]` of the stretch the
 *  position was saved under: a position counts only for a stretch with the same bounds. */
export interface MemberSnapshot {
  rev: number
  position: number | null
  bounds: [number, number] | null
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

/** One student's cell for one step. `progress` is 0 to 1; `score` and `max` are the last score
 *  reported; `seconds` is the time the step was on the student's screen, as reported. A step
 *  type that reports nothing fills in only `status`. */
export interface DashboardCell {
  status: 'not_started' | 'opened' | 'in_progress' | 'done'
  progress: number | null
  score: number | null
  max: number | null
  seconds: number
}

/** What an interactive page did since the last report (`POST /api/student/steps/report`):
 *  `progress` (0 to 1) and `score` are the last ones; `completed` is sent only as true; `events`
 *  (at most 50), `dropped` (events not sent) and `seconds` (0 to 120 on screen) add up. */
export interface StepReport {
  progress?: number
  score?: { points: number; max: number }
  completed?: true
  events?: { name: string; data: unknown }[]
  dropped?: number
  seconds?: number
}

/** `POST /api/teacher/lessons/{lid}/interactives`: the stored page and its original name. */
export interface InteractiveUpload {
  file: string
  name: string
  size: number
}

/** One student on the teacher's dashboard. `view_step` is a 0-based step position or null;
 *  `steps` is keyed by step id. */
export interface DashboardStudent {
  id: number
  name: string
  online: boolean
  view_step: number | null
  done: boolean
  stuck: boolean
  steps: Record<string, DashboardCell>
  /** Handout blanks filled and right; null when the lesson has no handout. */
  notes: { filled: number; correct: number } | null
}

/** One step's column on the dashboard. `position` is 0-based; `summary` is worded by the step's
 *  module. */
export interface DashboardStep {
  id: number
  position: number
  type: string
  title: string
  summary: Record<string, unknown>
}

/** `GET /api/teacher/runs/{rid}/steps/{sid}` for an interactive: one entry per student the
 *  dashboard lists, the class figures (the same as the column's summary) and how often each
 *  event name occurred, most first. */
export interface InteractiveDetail {
  students: {
    id: number
    name: string
    progress: number | null
    score: number | null
    max: number | null
    completed: boolean
    seconds: number
    last_event: { name: string; at: string } | null
    dropped: number
  }[]
  done: number
  of: number
  mean_score_pct: number | null
  events_by_name: { name: string; count: number }[]
}

/** One event an interactive page reported, newest first. `data` is whatever the page sent:
 *  untrusted, shown as text only. */
export interface StepEvent {
  name: string
  data: unknown
  at: string
}

/** The teacher's view of who is where. Each step's `summary` and each cell are worded by the
 *  step's module (`MODULES[type].summaryText` and `Cell`). */
export interface Dashboard {
  students: DashboardStudent[]
  steps: DashboardStep[]
  online: number
  of: number
  /** The class's handout figures; null when the lesson has no handout. */
  notes: { blanks: number; filled_pct: number; right_pct: number } | null
}

/** `GET /api/teacher/runs/{rid}/live`: `run` rides along only when its rev moved. */
export interface RunLive {
  server_time: string
  run?: RunSnapshot
  dashboard: Dashboard
}

/** A row of `GET /api/teacher/runs?live=1`. */
export interface LiveRunRow {
  id: number
  lesson_id: number
  lesson_title: string
  class_id: number
  class_name: string
  started_at: string
}
