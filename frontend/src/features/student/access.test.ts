import { describe, expect, it } from 'vitest'
import type { MemberSnapshot, RunSnapshot } from '../../lib/types'
import { accessOf, viewPosition } from './access'

const base = {
  status: 'live', current_step: 2, stretch: null,
} as unknown as RunSnapshot
const stretch = { ...base, stretch: { first: 1, last: 2 } } as RunSnapshot

// Mirrors backend/tests/test_runs.py::test_access_rules, row for row.
describe('accessOf', () => {
  it('following: before the teacher is review, at it open, after it locked', () => {
    expect([0, 1, 2, 3].map((p) => accessOf(base, p))).toEqual(['review', 'review', 'open', 'locked'])
  })
  it('a stretch: before first is review, first..last open, after last locked', () => {
    expect([0, 1, 2, 3].map((p) => accessOf(stretch, p))).toEqual(['review', 'open', 'open', 'locked'])
  })
  it('an ended run is all review', () => {
    expect(accessOf({ ...base, status: 'ended' }, 3)).toBe('review')
    expect(accessOf({ ...stretch, status: 'ended' }, 2)).toBe('review')
  })
})

const me = (position: number | null, bounds: [number, number] | null) =>
  ({ position, bounds }) as Pick<MemberSnapshot, 'position' | 'bounds'>

describe('viewPosition', () => {
  it('a stretch shows the student\'s own position within first..last+1, else first', () => {
    expect(viewPosition(stretch, me(null, null))).toBe(1)
    expect(viewPosition(stretch, me(3, [1, 2]))).toBe(3)
    expect(viewPosition(stretch, me(0, [1, 2]))).toBe(1)
    expect(viewPosition(stretch, me(4, [1, 2]))).toBe(1)
  })
  it('following shows the teacher\'s step whatever the student\'s position', () => {
    expect(viewPosition(base, me(0, [1, 2]))).toBe(2)
    expect(viewPosition(base, me(null, null))).toBe(2)
  })
  it('a place saved under other bounds is ignored', () => {
    const wide = { ...base, stretch: { first: 2, last: 6 } } as RunSnapshot
    expect(viewPosition(wide, me(5, [4, 6]))).toBe(2)
    expect(viewPosition(wide, me(5, null))).toBe(2)
  })
  it('reopening the same stretch returns the saved place', () => {
    const same = { ...base, stretch: { first: 2, last: 4 } } as RunSnapshot
    expect(viewPosition(same, me(3, [2, 4]))).toBe(3)
  })
  it('done is kept for the same stretch only', () => {
    const same = { ...base, stretch: { first: 2, last: 4 } } as RunSnapshot
    const other = { ...base, stretch: { first: 3, last: 6 } } as RunSnapshot
    expect(viewPosition(same, me(5, [2, 4]))).toBe(5)
    expect(viewPosition(other, me(5, [2, 4]))).toBe(3) // 5 was "done" there, a real step here
  })
})
