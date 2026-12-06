import { getToken, onUnauthorized, type Scope } from './auth'
import { clientId } from './drafts'
import type { AnswerItem, RunNotesDetail, StudentHandoutData, TeacherHandout } from '../features/handout/types'
import type {
  ClassDetail, ClassSummary, InteractiveDetail, InteractiveUpload, LessonDetail, LessonSummary, LiveRunRow,
  MemberSnapshot, RunLive, RunSnapshot, Step, StepInput, StepReport, StudentRow, StudentState,
  StepEvent, TeacherAccount, TeacherMe,
} from './types'

export const BASE = (import.meta.env.VITE_API_BASE ?? 'http://localhost:8000').replace(/\/+$/, '')

export class ApiError extends Error {
  /** `detail` is the body's `detail` (what the message is made from); `body` is the whole parsed
   *  body, for a refusal that carries more beside it. */
  constructor(readonly status: number, readonly detail: unknown, readonly body: unknown = null) {
    super(detailText(detail))
    this.name = 'ApiError'
  }
}

/** The backend sends a string `detail` for what it refuses itself and an array of
 *  {loc, msg} for a FastAPI validation 422; interpolating the array prints [object Object]. */
function detailText(d: unknown): string {
  if (typeof d === 'string') return d
  if (Array.isArray(d)) {
    return d
      .map((e: { loc?: unknown[]; msg?: string }) =>
        `${(e.loc ?? []).slice(1).join('.') || 'request'}: ${e.msg ?? 'invalid'}`)
      .join('; ')
  }
  return 'request failed'
}

/** What a write that never reached the server (a timeout, a dropped connection) says. */
export const NETWORK_MESSAGE = "Couldn't reach the server. Try again."

/** Writes (and any request that carries no signal of its own) give up after this long. */
export const REQUEST_TIMEOUT_MS = 8000

/** The words for a failed write: the server's own reason when it answered, else
 *  NETWORK_MESSAGE. */
export function failureMessage(e: unknown): string {
  return e instanceof ApiError ? e.message : NETWORK_MESSAGE
}

export async function failure(res: Response): Promise<ApiError> {
  let body: unknown = null
  try { body = await res.json() } catch { /* empty or non-JSON body */ }
  const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : 'request failed'
  return new ApiError(res.status, detail, body)
}

/** Sends the scope's bearer. Throws ApiError on non-2xx; a 401 clears that scope's token
 *  and announces it before throwing. `body` may be FormData (multipart: the browser sets
 *  the Content-Type and its boundary, so none is set here) or anything JSON-serialisable. */
async function send(
  scope: Scope, method: string, path: string, body?: unknown, init: RequestInit = {},
): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = getToken(scope)
  if (token) headers.set('Authorization', `Bearer ${token}`)
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers.set('Content-Type', 'application/json')
    payload = JSON.stringify(body)
  }
  // A request with no signal of its own (every write) is given up after 8 s, so a reply lost on
  // school Wi-Fi cannot freeze the caller. A poll brings its own signal and keeps it, and an
  // upload (a large body on a slow link) is left to take as long as it needs.
  const timer = init.signal || body instanceof FormData ? null : new AbortController()
  const timeout = timer ? setTimeout(() => timer.abort(), REQUEST_TIMEOUT_MS) : undefined
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init, method, headers, body: payload, ...(timer && { signal: timer.signal }),
    })
  } finally {
    clearTimeout(timeout)
  }
  if (!res.ok) {
    if (res.status === 401) onUnauthorized(scope)
    throw await failure(res)
  }
  return res
}

export async function request<T>(
  scope: Scope, method: string, path: string, body?: unknown, init?: RequestInit,
): Promise<T> {
  const res = await send(scope, method, path, body, init)
  if (res.status === 204) return undefined as T
  return res.json()
}

/** Signing in happens before any identity exists. Deliberately not request(): that reads a
 *  token from storage whenever one is present, and a teacher testing a student sign-in in
 *  another tab must never have theirs attached. A separate function leaves no flag to forget. */
async function publicRequest<T>(method: string, path: string, body: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw await failure(res)
  return res.json()
}

const t = <T>(method: string, path: string, body?: unknown, init?: RequestInit) =>
  request<T>('teacher', method, path, body, init)

/** A report's body, field by field: nothing the caller adds beside these reaches the server. */
function reportBody(stepId: number, r: StepReport) {
  return {
    step_id: stepId,
    progress: r.progress,
    score: r.score && { points: r.score.points, max: r.score.max },
    completed: r.completed,
    events: r.events?.map((e) => ({ name: e.name, data: e.data })),
    dropped: r.dropped,
    seconds: r.seconds,
  }
}

export const api = {
  /** Public sign-in routes (`/api/signin*`, Task 4): no bearer is sent, and they may carry a
   *  student id, which the student routes below never do. */
  signin: {
    lookup: (code: string) =>
      publicRequest<{ class_name: string; students: { id: number; name: string }[] }>(
        'POST', '/api/signin/class', { code }),
    signIn: (code: string, studentId: number, pin: string) =>
      publicRequest<{ token: string; student: { id: number; name: string }; class_name: string }>(
        'POST', '/api/signin', { code, student_id: studentId, pin }),
  },

  /** No function here takes a class, run or student id: the backend reads all three from the
   *  bearer token. api.test.ts calls every function in this object with stub arguments and fails
   *  if any path, query or body carries `class_id`, `run_id` or `student_id`. */
  student: {
    /** Always 200. `run` and `me` come back only when their rev differs from the one sent. */
    state: (revs: { run_rev: number; me_rev: number }, init?: RequestInit) =>
      request<StudentState>(
        'student', 'GET', `/api/student/state?run_rev=${revs.run_rev}&me_rev=${revs.me_rev}`,
        undefined, init),
    /** 409 while the teacher leads or no lesson is live; 422 outside the open stretch. */
    move: (position: number) =>
      request<{ me: MemberSnapshot }>('student', 'POST', '/api/student/move', { position }),
    /** 204. 409 when no lesson is live; 404 for a step that is not in the lesson. */
    opened: (stepId: number) =>
      request<void>('student', 'POST', '/api/student/opened', { step_id: stepId }),
    /** The live run's handout with the student's own answers (`results` once released). 409 when
     *  no lesson is live; 404 when the lesson has no handout. */
    handout: () => request<StudentHandoutData>('student', 'GET', '/api/student/handout'),
    /** Saves blanks, at most 100: `{saved, ignored}` by blank id (ignored: this tab already saved a
     *  later seq). 409 once the grace after the end or the release is over; 422 refuses the whole
     *  batch (a blank the handout no longer has). `init` lets a page that is going away send it
     *  with `keepalive`; the bearer is attached as for any request. */
    saveAnswers: (items: AnswerItem[], init?: RequestInit) =>
      request<{ saved: number[]; ignored: number[] }>(
        'student', 'POST', '/api/student/handout/answers', { client: clientId(), answers: items }, init),
    /** An interactive step's report (204). A step that is open or in review takes it; 409 for a
     *  locked step or no live lesson; 422 refuses the whole report for one bad figure. `init`
     *  lets a page that is going away send it with `keepalive`. */
    report: (stepId: number, report: StepReport, init?: RequestInit) =>
      request<void>('student', 'POST', '/api/student/steps/report', reportBody(stepId, report), init),
    /** Keeps the page's state for this student and step (204). 409 as for `report`; 422 over
     *  64 KB, or for JSON the server cannot keep. */
    save: (stepId: number, state: unknown) =>
      request<void>('student', 'POST', '/api/student/steps/save', { step_id: stepId, state }),
    /** What the student last saved on the step, null before any save. */
    load: (stepId: number) =>
      request<{ state: unknown }>('student', 'POST', '/api/student/steps/load', { step_id: stepId }),
  },

  /** The teacher's console: ids go in the URL path, never a body or query string. */
  teacher: {
    login: (username: string, password: string) =>
      publicRequest<{ token: string }>('POST', '/api/teacher/login', { username, password }),
    me: () => t<TeacherMe>('GET', '/api/teacher/me'),
    /** The admin's alone (403 otherwise): a copy of the whole database, as a file. */
    backup: async (): Promise<Blob> => (await send('teacher', 'GET', '/api/teacher/backup')).blob(),
    /** The admin's alone (403 otherwise): the teacher accounts. */
    accounts: {
      list: () => t<TeacherAccount[]>('GET', '/api/teacher/accounts'),
      create: (username: string, password: string) =>
        t<{ id: number }>('POST', '/api/teacher/accounts', { username, password }),
      delete: (teacherId: number) => t<void>('DELETE', `/api/teacher/accounts/${teacherId}`),
    },
    /** The teacher's own classes. Another teacher's id answers 404. `importRoster` answers 422
     *  with `detail: {problems: string[]}` when any line is refused (nothing is added then). */
    classes: {
      list: () => t<ClassSummary[]>('GET', '/api/teacher/classes'),
      create: (name: string) =>
        t<{ id: number; name: string; code: string }>('POST', '/api/teacher/classes', { name }),
      get: (cid: number) => t<ClassDetail>('GET', `/api/teacher/classes/${cid}`),
      rename: (cid: number, name: string) =>
        t<{ id: number; name: string }>('PATCH', `/api/teacher/classes/${cid}`, { name }),
      remove: (cid: number) => t<void>('DELETE', `/api/teacher/classes/${cid}`),
      importRoster: (cid: number, text: string) =>
        t<StudentRow[]>('POST', `/api/teacher/classes/${cid}/roster`, { text }),
      addStudent: (cid: number, name: string, studentRef: string) =>
        t<StudentRow>('POST', `/api/teacher/classes/${cid}/students`, { name, student_ref: studentRef }),
      removeStudent: (cid: number, sid: number) =>
        t<void>('DELETE', `/api/teacher/classes/${cid}/students/${sid}`),
      resetPin: (cid: number, sid: number) =>
        t<{ pin: string }>('POST', `/api/teacher/classes/${cid}/students/${sid}/pin`),
      unlock: (cid: number, sid: number) =>
        t<void>('POST', `/api/teacher/classes/${cid}/students/${sid}/unlock`),
    },
    /** The teacher's own lessons. Another teacher's id answers 404. `uploadDeck` answers 202
     *  and converts in the background (409 while one is converting, 413 over 50 MB, 415 not a
     *  .pptx); `putSteps` answers 422 with `detail: {step, message}` (step is 0-based). */
    lessons: {
      list: () => t<LessonSummary[]>('GET', '/api/teacher/lessons'),
      create: (title: string) => t<{ id: number; title: string }>('POST', '/api/teacher/lessons', { title }),
      get: (lid: number) => t<LessonDetail>('GET', `/api/teacher/lessons/${lid}`),
      rename: (lid: number, title: string) =>
        t<{ id: number; title: string }>('PATCH', `/api/teacher/lessons/${lid}`, { title }),
      remove: (lid: number) => t<void>('DELETE', `/api/teacher/lessons/${lid}`),
      uploadDeck: (lid: number, file: File) => {
        const form = new FormData()
        form.append('file', file)
        return t<{ job_id: number }>('PUT', `/api/teacher/lessons/${lid}/deck`, form)
      },
      putSteps: (lid: number, steps: StepInput[]) =>
        t<{ steps: Step[]; problems: string[] }>('PUT', `/api/teacher/lessons/${lid}/steps`, { steps }),
      /** The lesson's handout (a .docx). Every write answers the teacher view. 409 during a live
       *  run, 413 over 20 MB, 415 not a .docx, 422 with a `detail` for an unreadable file; `blank`
       *  offsets are code points into the text run, not UTF-16 units. */
      uploadHandout: (lid: number, file: File) => {
        const form = new FormData()
        form.append('file', file)
        return t<TeacherHandout>('PUT', `/api/teacher/lessons/${lid}/handout`, form)
      },
      handout: (lid: number) => t<TeacherHandout>('GET', `/api/teacher/lessons/${lid}/handout`),
      /** Stores an interactive's page (one .html / .htm file, UTF-8, at most 5 MB): 415 not HTML,
       *  413 too large, 422 not UTF-8. The step's settings take the `file` and `name` back. */
      uploadInteractive: (lid: number, file: File) => {
        const form = new FormData()
        form.append('file', file)
        return t<InteractiveUpload>('POST', `/api/teacher/lessons/${lid}/interactives`, form)
      },
      removeHandout: (lid: number) => t<void>('DELETE', `/api/teacher/lessons/${lid}/handout`),
      setSlides: (lid: number, sectionId: number, slides: number[]) =>
        t<TeacherHandout>('PUT', `/api/teacher/lessons/${lid}/handout/sections/${sectionId}/slides`, { slides }),
      editBlank: (lid: number, blankId: number, patch: { answers?: string[]; match_case?: boolean }) =>
        t<TeacherHandout>('PATCH', `/api/teacher/lessons/${lid}/handout/blanks/${blankId}`, patch),
      makeBlank: (lid: number, at: { section_id: number; run_id: number; start: number; end: number }) =>
        t<TeacherHandout>('POST', `/api/teacher/lessons/${lid}/handout/blanks`, at),
      unblank: (lid: number, blankId: number) =>
        t<TeacherHandout>('DELETE', `/api/teacher/lessons/${lid}/handout/blanks/${blankId}`),
    },
    /** The teacher's own runs. Another teacher's id answers 404. Every write answers
     *  `{run: snapshot}` (apply it at once); a refusal is 409 with a `detail` to show, a bad
     *  value 422. `live` is the poll: `run` comes back only when its rev differs from `rev`. */
    runs: {
      start: (lessonId: number, classId: number) =>
        t<{ id: number }>('POST', '/api/teacher/runs', { lesson_id: lessonId, class_id: classId }),
      listLive: () => t<LiveRunRow[]>('GET', '/api/teacher/runs?live=1'),
      live: (rid: number, rev: number, init?: RequestInit) =>
        t<RunLive>('GET', `/api/teacher/runs/${rid}/live?rev=${rev}`, undefined, init),
      notes: (rid: number) =>
        t<{ position: number; notes: string }[]>('GET', `/api/teacher/runs/${rid}/notes`),
      move: (rid: number, direction: 'next' | 'back', expectedStep: number, expectedSlide: number) =>
        t<{ run: RunSnapshot }>('POST', `/api/teacher/runs/${rid}/move`,
          { direction, expected_step: expectedStep, expected_slide: expectedSlide }),
      goto: (rid: number, step: number, slide?: number) =>
        t<{ run: RunSnapshot }>('POST', `/api/teacher/runs/${rid}/goto`,
          slide === undefined ? { step } : { step, slide }),
      openStretch: (rid: number, first: number, last: number) =>
        t<{ run: RunSnapshot }>('POST', `/api/teacher/runs/${rid}/stretch`, { first, last }),
      closeStretch: (rid: number, to?: number) =>
        t<{ run: RunSnapshot }>('POST', `/api/teacher/runs/${rid}/stretch/close`,
          to === undefined ? {} : { to }),
      setTimer: (rid: number, seconds: number) =>
        t<{ run: RunSnapshot }>('POST', `/api/teacher/runs/${rid}/timer`, { seconds }),
      extendTimer: (rid: number, seconds: number) =>
        t<{ run: RunSnapshot }>('POST', `/api/teacher/runs/${rid}/timer/extend`, { seconds }),
      clearTimer: (rid: number) =>
        t<{ run: RunSnapshot }>('DELETE', `/api/teacher/runs/${rid}/timer`),
      end: (rid: number) => t<{ run: RunSnapshot }>('POST', `/api/teacher/runs/${rid}/end`),
      reopen: (rid: number) => t<{ run: RunSnapshot }>('POST', `/api/teacher/runs/${rid}/reopen`),
      /** Release the answers: students see which are right and their notes turn read-only. */
      release: (rid: number) => t<{ run: RunSnapshot }>('POST', `/api/teacher/runs/${rid}/release`),
      /** A step's detail panel figures (`type` says which module shaped `detail`). 404 for a
       *  step type with none. */
      stepDetail: (rid: number, sid: number, init?: RequestInit) =>
        t<{ type: string; detail: InteractiveDetail }>(
          'GET', `/api/teacher/runs/${rid}/steps/${sid}`, undefined, init),
      /** One student's events on a step, newest first, at most 200. */
      stepEvents: (rid: number, sid: number, stid: number, init?: RequestInit) =>
        t<{ events: StepEvent[] }>(
          'GET', `/api/teacher/runs/${rid}/steps/${sid}/students/${stid}/events`, undefined, init),
      /** How the class did on each blank. 404 when the lesson has no handout. */
      handout: (rid: number, init?: RequestInit) =>
        t<RunNotesDetail>('GET', `/api/teacher/runs/${rid}/handout`, undefined, init),
    },
  },
}
