import { useCallback, useEffect, useRef } from 'react'
import { api, ApiError } from '../../lib/api'
import type { RunPoll } from '../../lib/runPoll'
import type { RunSnapshot } from '../../lib/types'

/** Next and Back for one run, posting the position currently shown. While a move is in flight
 *  further ones are dropped: a ref, not a disabled button, because keys and clicks on the
 *  presenter page can arrive faster than React re-renders. Resolves to the refusal's message,
 *  or null. The next poll brings the true position after a refusal. */
export function useRunMove(rid: number, run: RunSnapshot | null, apply: RunPoll['apply']) {
  const shown = useRef(run)
  shown.current = run
  const flying = useRef(false)
  const alive = useRef(true)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  return useCallback(async (direction: 'next' | 'back'): Promise<string | null> => {
    const r = shown.current
    if (flying.current || !r || r.status !== 'live') return null
    flying.current = true
    try {
      const res = await api.teacher.runs.move(rid, direction, r.current_step, r.current_slide)
      if (alive.current) apply({ run: res.run })
      return null
    } catch (e) {
      return e instanceof ApiError ? e.message : "Couldn't move. Try again."
    } finally {
      flying.current = false
    }
  }, [rid, apply])
}
