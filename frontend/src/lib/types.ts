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
