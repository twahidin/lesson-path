import { useLayoutEffect, useRef, useState } from 'react'
import { api, ApiError, BASE, failureMessage } from '../lib/api'
import { attachLessonBridge, type LessonHandlers } from '../modules/interactive/bridge'
import { createReporter, type Reporter } from '../modules/interactive/reporter'
import { throttledSaves } from '../modules/interactive/saves'

/** Where a page's calls go:
 *  - `live` (the step is open and the run live): reports, saves and loads reach the server;
 *  - `review` (looking back, or the class has moved on): `load` reads the server, and writes
 *    resolve without being kept;
 *  - `preview` (the teacher's Try it, and the projector): save and load use memory, and nothing
 *    else goes anywhere. */
export type FrameMode = 'live' | 'review' | 'preview'

/** Exactly these: never `allow-same-origin`, which would give the uploaded page this page's
 *  sessionStorage and the bearer token in it. */
export const SANDBOX = 'allow-scripts allow-forms allow-modals'

/** What a page's `lesson.save` rejects with once the step is closed (a 409). */
export const CLOSED = 'Not saved: this step is closed'

interface Props {
  /** The stored page's content hash (the step's `settings.file`). */
  file: string
  /** The frame's accessible name. */
  title: string
  mode: FrameMode
  stepId: number
}

/** Loads share one request: a load made while one is in flight takes that one's answer (its
 *  value or its refusal), unless a save was sent after it started (`writes()` moved). Then one
 *  follow-up request, shared by every such load, goes once the first settles. So a page that
 *  loads in a loop costs at most two requests at a time, and every call is answered. */
function sharedLoad(read: () => Promise<unknown>, writes: () => number): () => Promise<unknown> {
  let current: { since: number; result: Promise<unknown> } | null = null
  let next: Promise<unknown> | null = null
  const start = () => {
    let result: Promise<unknown>
    try {
      result = read()
    } catch (e) {
      result = Promise.reject(e)
    }
    const entry = { since: writes(), result }
    current = entry
    result.finally(() => { if (current === entry) current = null }).catch(() => undefined)
    return result
  }
  return () => {
    if (!current) return start()
    if (current.since === writes()) return current.result
    next ??= current.result.catch(() => undefined).then(() => {
      next = null
      return start()
    })
    return next
  }
}

async function liveSave(stepId: number, state: unknown): Promise<void> {
  try {
    await api.student.save(stepId, state)
  } catch (e) {
    throw new Error(e instanceof ApiError && e.status === 409 ? CLOSED : failureMessage(e))
  }
}

async function serverLoad(stepId: number): Promise<unknown> {
  try {
    return (await api.student.load(stepId)).state ?? null
  } catch (e) {
    throw new Error(failureMessage(e))
  }
}

/** An uploaded interactive in a sandboxed frame that fills its box, with the bridge answering the
 *  page's `lesson` calls as `mode` says. The bridge is attached before the page can load (a page
 *  may call `lesson.load()` while it is still loading) and again on each `load` event. A change of
 *  mode keeps the page as it is: from `live`, the reporter first sends what it held, and a save
 *  waiting its turn goes at once. Live saves start at most one a second (`throttledSaves`), and a
 *  load waits for the saves the page already made, so it never reads the server before them. The
 *  page is told nothing about the student: its address is the file's alone. */
export default function InteractiveFrame({ file, title, mode, stepId }: Props) {
  const frameRef = useRef<HTMLIFrameElement>(null)
  const now = useRef({ mode, stepId })
  const reporter = useRef<Reporter | null>(null)
  useLayoutEffect(() => { now.current = { mode, stepId } }, [mode, stepId])

  // One handlers object for the frame's life; each call reads the mode it is made in.
  const [{ handlers, saves }] = useState(() => {
    let memory: unknown = null
    // Saves made so far: a load that started before the latest one may not have it.
    let writes = 0
    // A save belongs to the step it was made on, whenever its turn comes.
    const saves = throttledSaves<{ stepId: number; state: unknown }>((s) => liveSave(s.stepId, s.state))
    const load = sharedLoad(() => serverLoad(now.current.stepId), () => writes)
    const handlers: LessonHandlers = {
      progress: (v) => reporter.current?.progress(v),
      score: (points, max) => reporter.current?.score(points, max),
      event: (name, data) => reporter.current?.event(name, data),
      complete: () => reporter.current?.complete(),
      dropped: () => reporter.current?.dropped(),
      save: (state) => {
        const { mode: m, stepId: sid } = now.current
        if (m === 'preview') { memory = state; return Promise.resolve() }
        if (m === 'review') return Promise.resolve()
        writes += 1
        return saves.save({ stepId: sid, state })
      },
      load: () => (now.current.mode === 'preview' ? Promise.resolve(memory) : saves.settled().then(() => load())),
    }
    return { handlers, saves }
  })

  // A layout effect, like the bridge's: no call the page makes once it is attached finds no
  // reporter, and a turn to review (or the frame going away) sends what was held, and a save
  // waiting its turn, in the same commit. A save waiting its turn also goes at once when the
  // page is hidden or goes away, as the reporter's and the handout's do: an iPad with its cover
  // closed suspends timers, so its turn could come after the lesson's grace, or never. No
  // `keepalive` (unlike those two): the browser's 64 KB keepalive budget is shared with them on
  // the same pagehide, and a state of up to 64 KB could make it refuse the request outright.
  useLayoutEffect(() => {
    if (mode !== 'live') return
    const r = createReporter(stepId)
    reporter.current = r
    const onPageHide = () => saves.flush()
    const onVisibility = () => { if (document.visibilityState === 'hidden') saves.flush() }
    window.addEventListener('pagehide', onPageHide)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      window.removeEventListener('pagehide', onPageHide)
      document.removeEventListener('visibilitychange', onVisibility)
      if (reporter.current === r) reporter.current = null
      r.dispose()
      saves.flush()
    }
  }, [mode, stepId, saves])

  useLayoutEffect(() => {
    const frame = frameRef.current
    if (!frame) return
    let detach = attachLessonBridge(frame, handlers)
    const onLoad = () => {
      detach()
      detach = attachLessonBridge(frame, handlers)
    }
    frame.addEventListener('load', onLoad)
    return () => {
      frame.removeEventListener('load', onLoad)
      detach()
    }
  }, [handlers])

  return (
    <iframe
      ref={frameRef}
      className="interactive-frame"
      src={`${BASE}/api/interactives/${encodeURIComponent(file)}`}
      title={title}
      sandbox={SANDBOX}
      referrerPolicy="no-referrer"
    />
  )
}
