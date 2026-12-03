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
