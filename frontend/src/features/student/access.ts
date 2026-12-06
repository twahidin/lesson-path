import type { MemberSnapshot, RunSnapshot } from '../../lib/types'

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
 *  in a stretch their own saved position (`last + 1` is done), but only when it was saved under
 *  this same stretch (`bounds` equal to `[first, last]`) and lies in `first..last + 1`, else `first`. */
export function viewPosition(
  run: RunSnapshot,
  me: Pick<MemberSnapshot, 'position' | 'bounds'>,
): number {
  if (!run.stretch) return run.current_step
  const { first, last } = run.stretch
  const { position, bounds } = me
  if (
    position !== null && bounds !== null && bounds[0] === first && bounds[1] === last &&
    position >= first && position <= last + 1
  ) {
    return position
  }
  return first
}
