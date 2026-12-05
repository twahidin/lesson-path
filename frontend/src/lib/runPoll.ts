import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from './api'
import type { Dashboard, RunLive, RunSnapshot } from './types'

const VISIBLE_MS = 1000
const HIDDEN_MS = 4000
const OFFLINE_AFTER = 2
// A request that never answers is a failure like any other; without a limit the chain
// would wait on it forever and "offline" could never show.
const REQUEST_TIMEOUT_MS = 8000

export interface RunPoll {
  run: RunSnapshot | null
  dashboard: Dashboard | null
  /** Server clock minus local clock, refreshed on every poll. */
  serverOffsetMs: number
  /** Two or more consecutive failed polls. */
  offline: boolean
  /** The run does not exist or is not this teacher's (404). */
  missing: boolean
  /** Fold a write's response into state now, instead of waiting for the next poll. */
  apply(partial: Partial<RunLive>): void
}

const intervalNow = () => (document.visibilityState === 'visible' ? VISIBLE_MS : HIDDEN_MS)

/** The teacher's poll of one run: GET /api/teacher/runs/{id}/live. One chained `setTimeout`
 *  (the delay changes with tab visibility, and a response must finish before the next request
 *  is scheduled), an in-flight guard, and revisions that only move forward. */
export function useRunPoll(runId: number): RunPoll {
  const [run, setRun] = useState<RunSnapshot | null>(null)
  const [dashboard, setDashboard] = useState<Dashboard | null>(null)
  const [serverOffsetMs, setServerOffsetMs] = useState(0)
  const [offline, setOffline] = useState(false)
  const [missing, setMissing] = useState(false)
  // -1 is the backend's "I have nothing"; a run's rev starts at 0.
  const rev = useRef(-1)

  const apply = useCallback((s: Partial<RunLive>) => {
    // A poll that was already in flight when a write was applied carries an older snapshot;
    // taking it would roll the screen back until the next poll.
    if (s.run && s.run.rev >= rev.current) {
      rev.current = s.run.rev
      setRun(s.run)
    }
    if (s.dashboard) setDashboard(s.dashboard)
    if (s.server_time) setServerOffsetMs(Date.parse(s.server_time) - Date.now())
  }, [])

  useEffect(() => {
    rev.current = -1
    setRun(null)
    setDashboard(null)
    setMissing(false)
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
        const res = await api.teacher.runs.live(runId, rev.current, { signal: req.signal })
        if (stopped) return
        failures = 0
        setOffline(false)
        apply(res)
      } catch (e) {
        if (stopped) return
        // 401: lib/api.ts already cleared the token and announced it. 404: not this teacher's.
        // Polling on would only repeat the refusal.
        if (e instanceof ApiError && (e.status === 401 || e.status === 404)) {
          if (e.status === 404) setMissing(true)
          stopped = true
          return
        }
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
  }, [runId, apply])

  return { run, dashboard, serverOffsetMs, offline, missing, apply }
}
