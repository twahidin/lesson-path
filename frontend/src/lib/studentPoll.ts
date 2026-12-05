import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from './api'
import type { MemberSnapshot, RunSnapshot, StudentState } from './types'

const VISIBLE_MS = 1000
const HIDDEN_MS = 4000
const OFFLINE_AFTER = 2
// A request that never answers is a failure like any other; without a limit the chain
// would wait on it forever and "offline" could never show.
const REQUEST_TIMEOUT_MS = 8000

export interface StudentPoll {
  run: RunSnapshot | null
  me: MemberSnapshot | null
  /** The live run's id; null when none is live (or before the first answer). */
  runId: number | null
  className: string
  /** Server clock minus local clock, refreshed on every poll. Count timers down from
   *  `Date.now() + serverOffsetMs`. */
  serverOffsetMs: number
  /** Two or more consecutive failed polls. */
  offline: boolean
  /** A run was live on this device and now none is. */
  ended: boolean
  /** Counts answered polls; lets a caller retry bookkeeping at most once per poll. */
  polls: number
  /** Fold a write's response into state now, instead of waiting for the next poll. */
  apply(partial: Partial<StudentState>): void
}

const intervalNow = () => (document.visibilityState === 'visible' ? VISIBLE_MS : HIDDEN_MS)

/** The student's poll: GET /api/student/state, which is also the presence heartbeat. One chained
 *  `setTimeout`, not `setInterval`: the delay changes with tab visibility, and a response must
 *  finish before the next request is scheduled. */
export function useStudentPoll(): StudentPoll {
  const [run, setRun] = useState<RunSnapshot | null>(null)
  const [me, setMe] = useState<MemberSnapshot | null>(null)
  const [runId, setRunId] = useState<number | null>(null)
  const [className, setClassName] = useState('')
  const [serverOffsetMs, setServerOffsetMs] = useState(0)
  const [offline, setOffline] = useState(false)
  const [ended, setEnded] = useState(false)
  const [polls, setPolls] = useState(0)

  // The revisions the next request sends, and the run they belong to. Refs, not state: they
  // must be current inside the loop, and changing them must not restart it. -1 is the
  // backend's "I have nothing"; a run's rev starts at 0, so 0 would read as "up to date".
  const revs = useRef({ run: -1, me: -1 })
  const held = useRef<number | null | undefined>(undefined) // undefined: nothing answered yet

  const merge = useCallback((s: Partial<StudentState>) => {
    if (s.run_id !== undefined && s.run_id !== held.current) {
      // A new run starts at rev 0. A device still holding the old run's revs would be told
      // "unchanged" and never receive the new snapshot, so everything held is dropped.
      const previous = held.current
      held.current = s.run_id
      revs.current = { run: -1, me: -1 }
      setRun(null)
      setMe(null)
      setRunId(s.run_id)
      if (s.run_id !== null) setEnded(false)
      else if (typeof previous === 'number') setEnded(true)
    }
    // A response that was already in flight when a newer write was applied carries an older
    // snapshot; taking it would roll the screen back until the next poll.
    if (s.run && s.run.rev >= revs.current.run) {
      revs.current.run = s.run.rev
      setRun(s.run)
    }
    if (s.me && s.me.rev >= revs.current.me) {
      revs.current.me = s.me.rev
      setMe(s.me)
    }
    if (s.class_name !== undefined) setClassName(s.class_name)
    if (s.server_time) setServerOffsetMs(Date.parse(s.server_time) - Date.now())
  }, [])

  useEffect(() => {
    let stopped = false
    let inFlight = false
    let failures = 0
    let timer: ReturnType<typeof setTimeout> | undefined
    let current: AbortController | null = null

    const schedule = () => {
      clearTimeout(timer)
      if (!stopped) timer = setTimeout(tick, intervalNow())
    }

    async function tick() {
      if (stopped || inFlight) return
      inFlight = true
      const req = new AbortController()
      current = req
      const killer = setTimeout(() => req.abort(), REQUEST_TIMEOUT_MS)
      try {
        const res = await api.student.state(
          { run_rev: revs.current.run, me_rev: revs.current.me }, { signal: req.signal })
        if (stopped) return
        failures = 0
        setOffline(false)
        merge(res)
        setPolls((n) => n + 1)
      } catch (e) {
        if (stopped) return
        // 401: lib/api.ts already cleared the token and announced it; RequireAuth redirects.
        // Polling on would only repeat the refusal.
        if (e instanceof ApiError && e.status === 401) { stopped = true; return }
        failures += 1
        if (failures >= OFFLINE_AFTER) setOffline(true)
      } finally {
        clearTimeout(killer)
        current = null
        inFlight = false
      }
      schedule()
    }

    const onVisibility = () => {
      if (stopped || inFlight) return // the in-flight tick re-arms with the current interval
      clearTimeout(timer)
      // Coming back to the tab: refresh now rather than show up to four seconds of stale state.
      if (document.visibilityState === 'visible') void tick()
      else schedule()
    }

    document.addEventListener('visibilitychange', onVisibility)
    void tick()
    return () => {
      stopped = true
      clearTimeout(timer)
      current?.abort()
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [merge])

  return { run, me, runId, className, serverOffsetMs, offline, ended, polls, apply: merge }
}
