import { clearDrafts } from './drafts'

const STUDENT = 'tlp.student.token'
const TEACHER = 'tlp.teacher.token'
// Not a credential: who this tab signed in as. The poll does not carry the caller's own
// identity, and a screen needs it to greet them and to tell their work from others'.
const ME = 'tlp.student.me'

export type Scope = 'student' | 'teacher'

// sessionStorage, never localStorage: these are shared classroom devices, and a token that
// outlives the tab is a token the next person inherits.
export const getStudentToken = () => sessionStorage.getItem(STUDENT)
export const setStudentToken = (t: string) => sessionStorage.setItem(STUDENT, t)
/** Signing the student out: their unsaved handout drafts go with them. */
export const clearStudentToken = () => {
  sessionStorage.removeItem(STUDENT)
  sessionStorage.removeItem(ME)
  clearDrafts()
}

export interface StudentMe { id: number; name: string; className: string }
export const setStudentMe = (me: StudentMe) => sessionStorage.setItem(ME, JSON.stringify(me))
export function getStudentMe(): StudentMe | null {
  try {
    const v = JSON.parse(sessionStorage.getItem(ME) ?? 'null')
    return v && typeof v.id === 'number' && typeof v.name === 'string' && typeof v.className === 'string'
      ? { id: v.id, name: v.name, className: v.className }
      : null
  } catch {
    return null
  }
}

export const getTeacherToken = () => sessionStorage.getItem(TEACHER)
export const setTeacherToken = (t: string) => sessionStorage.setItem(TEACHER, t)
export const clearTeacherToken = () => sessionStorage.removeItem(TEACHER)

export const getToken = (scope: Scope) =>
  scope === 'teacher' ? getTeacherToken() : getStudentToken()

/** The two tokens are a set. Whatever logs "the user" out must name the scope, or a
 *  teacher testing a student sign-in loses their own console session. */
export function onUnauthorized(scope: Scope): void {
  if (scope === 'teacher') clearTeacherToken()
  else clearStudentToken()
  window.dispatchEvent(new CustomEvent('tlp:unauthorized', { detail: { scope } }))
}
