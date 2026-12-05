import type { RunSnapshot } from '../../lib/types'

export type Access = 'open' | 'review' | 'locked'

/** What a student may do at step `position` (0-based). Mirrors `runs.access` in
 *  backend/app/services/runs.py: the screen must agree with the server about what is open. */
export function accessOf(run: RunSnapshot, position: number): Access {
  if (run.status !== 'live') return 'review'
  if (run.stretch) {
    if (position < run.stretch.first) return 'review'
    return position <= run.stretch.last ? 'open' : 'locked'
  }
  if (position < run.current_step) return 'review'
  return position === run.current_step ? 'open' : 'locked'
}

/** The step a student sees. Mirrors `runs.view_position`: the teacher's step when following;
 *  in a stretch their own (`last + 1` is done) when it lies in `first..last + 1`, else `first`. */
export function viewPosition(run: RunSnapshot, memberPosition: number | null): number {
  if (!run.stretch) return run.current_step
  const { first, last } = run.stretch
  if (memberPosition !== null && memberPosition >= first && memberPosition <= last + 1) {
    return memberPosition
  }
  return first
}
