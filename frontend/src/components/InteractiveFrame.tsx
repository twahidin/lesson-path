import { useLayoutEffect, useRef, useState } from 'react'
import { api, ApiError, BASE, failureMessage } from '../lib/api'
import { attachLessonBridge, type LessonHandlers } from '../modules/interactive/bridge'
import { createReporter, type Reporter } from '../modules/interactive/reporter'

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

/** One write at a time: a save that comes while one is in flight waits, and a later one replaces
 *  it, so a page that saves in a loop costs two requests, not hundreds. Every caller is answered:
 *  the waiting ones with the outcome of the write that carried their (or a later) state. */
function singleFlight(write: (state: unknown) => Promise<void>): (state: unknown) => Promise<void> {
  type Waiter = { resolve(): void; reject(e: unknown): void }
  let busy = false
  let queued: { state: unknown; waiters: Waiter[] } | null = null
  const start = (state: unknown, waiters: Waiter[]) => {
    busy = true
    let done: Promise<void>
    try {
      done = write(state)
    } catch (e) {
      done = Promise.reject(e)
    }
    done.then(
      () => waiters.forEach((w) => w.resolve()),
      (e: unknown) => waiters.forEach((w) => w.reject(e)),
    ).finally(() => {
      busy = false
      const next = queued
      queued = null
      if (next) start(next.state, next.waiters)
    })
  }
  return (state) => new Promise<void>((resolve, reject) => {
    const waiter = { resolve, reject }
    if (!busy) start(state, [waiter])
    else if (queued) { queued.state = state; queued.waiters.push(waiter) }
    else queued = { state, waiters: [waiter] }
  })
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
 *  mode keeps the page as it is: from `live`, the reporter first sends what it held. The page is
 *  told nothing about the student: its address is the file's alone. */
export default function InteractiveFrame({ file, title, mode, stepId }: Props) {
  const frameRef = useRef<HTMLIFrameElement>(null)
  const now = useRef({ mode, stepId })
  const reporter = useRef<Reporter | null>(null)
  useLayoutEffect(() => { now.current = { mode, stepId } }, [mode, stepId])

  // One handlers object for the frame's life; each call reads the mode it is made in.
  const [handlers] = useState<LessonHandlers>(() => {
    let memory: unknown = null
    const save = singleFlight((state) => liveSave(now.current.stepId, state))
    return {
      progress: (v) => reporter.current?.progress(v),
      score: (points, max) => reporter.current?.score(points, max),
      event: (name, data) => reporter.current?.event(name, data),
      complete: () => reporter.current?.complete(),
      dropped: () => reporter.current?.dropped(),
      save: (state) => {
        const { mode: m } = now.current
        if (m === 'preview') { memory = state; return Promise.resolve() }
        if (m === 'review') return Promise.resolve()
        return save(state)
      },
      load: () => {
        const { mode: m, stepId: id } = now.current
        return m === 'preview' ? Promise.resolve(memory) : serverLoad(id)
      },
    }
  })

  // A layout effect, like the bridge's: no call the page makes once it is attached finds no
  // reporter, and a turn to review sends what was held in the same commit.
  useLayoutEffect(() => {
    if (mode !== 'live') return
    const r = createReporter(stepId)
    reporter.current = r
    return () => {
      if (reporter.current === r) reporter.current = null
      r.dispose()
    }
  }, [mode, stepId])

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
