import { describe, expect, it } from 'vitest'
import type { RunSnapshot } from '../../lib/types'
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

describe('viewPosition', () => {
  it('a stretch shows the student\'s own position within first..last+1, else first', () => {
    expect(viewPosition(stretch, null)).toBe(1)
    expect(viewPosition(stretch, 3)).toBe(3)
    expect(viewPosition(stretch, 0)).toBe(1)
    expect(viewPosition(stretch, 4)).toBe(1)
  })
  it('following shows the teacher\'s step whatever the student\'s position', () => {
    expect(viewPosition(base, 0)).toBe(2)
    expect(viewPosition(base, null)).toBe(2)
  })
})
