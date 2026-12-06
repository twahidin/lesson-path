import { act, renderHook, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ORIGIN, server } from '../test/msw'
import { setStudentToken } from './auth'
import { useStudentPoll } from './studentPoll'
import type { MemberSnapshot, RunSnapshot, StudentState } from './types'

const run = (id: number, rev = 0, title = `Run ${id}`): RunSnapshot => ({
  id, rev, status: 'live', title, current_step: 0, current_slide: 0, stretch: null,
  timer: null, steps: [], slides: [], handout: null, answers_released: false,
})
const me = (rev = 0, position: number | null = null): MemberSnapshot => ({ rev, position, bounds: null, opened: [] })
const state = (s: Partial<StudentState>): StudentState => ({
  server_time: new Date().toISOString(), class_name: '3A', run_id: null, ...s,
})

/** Answers each poll from `script` in turn (the last answer repeats) and records the query. */
function script(answers: (StudentState | 'fail' | 401)[]) {
  const queries: { run_rev: string | null; me_rev: string | null }[] = []
  let i = 0
  server.use(
    http.get(`${ORIGIN}/api/student/state`, ({ request }) => {
      const u = new URL(request.url)
      queries.push({ run_rev: u.searchParams.get('run_rev'), me_rev: u.searchParams.get('me_rev') })
      const a = answers[Math.min(i++, answers.length - 1)]
      if (a === 'fail') return HttpResponse.error()
      if (a === 401) return HttpResponse.json({ detail: 'no' }, { status: 401 })
      return HttpResponse.json(a)
    }),
  )
  return queries
}

const tick = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })

beforeEach(() => {
  setStudentToken('s')
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
})
afterEach(() => {
  vi.useRealTimers()
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
})

describe('useStudentPoll', () => {
  it('sends -1 for both revs first, then the revs it holds', async () => {
    const q = script([state({ run_id: 1, run: run(1, 4), me: me(2) })])
    const { result } = renderHook(() => useStudentPoll())
    await waitFor(() => expect(result.current.run?.rev).toBe(4))
    await tick(1000)
    await waitFor(() => expect(q.length).toBeGreaterThanOrEqual(2))
    expect(q[0]).toEqual({ run_rev: '-1', me_rev: '-1' })
    expect(q[1]).toEqual({ run_rev: '4', me_rev: '2' })
    expect(result.current.className).toBe('3A')
  })

  it('a new run at the same rev replaces the old one (revs reset when run_id changes)', async () => {
    const q = script([
      state({ run_id: 1, run: run(1, 0), me: me(0) }),
      // run 2 is also at rev 0, so the server, told run_rev=0, leaves its snapshot out
      state({ run_id: 2 }),
      state({ run_id: 2, run: run(2, 0), me: me(0) }),
    ])
    const { result } = renderHook(() => useStudentPoll())
    await waitFor(() => expect(result.current.run?.title).toBe('Run 1'))
    await tick(1000)
    // the old run's snapshot is dropped at once, not shown against the new run id
    await waitFor(() => expect(result.current.runId).toBe(2))
    expect(result.current.run).toBeNull()
    expect(result.current.me).toBeNull()
    await tick(1000)
    await waitFor(() => expect(result.current.run?.title).toBe('Run 2'))
    expect(q[2]).toEqual({ run_rev: '-1', me_rev: '-1' })
  })

  it('a run that ends reads as ended; a null from the start does not', async () => {
    script([state({ run_id: null }), state({ run_id: null })])
    const first = renderHook(() => useStudentPoll())
    await waitFor(() => expect(first.result.current.className).toBe('3A'))
    expect(first.result.current.ended).toBe(false)
    first.unmount()

    script([state({ run_id: 1, run: run(1), me: me() }), state({ run_id: null })])
    const { result } = renderHook(() => useStudentPoll())
    await waitFor(() => expect(result.current.runId).toBe(1))
    expect(result.current.ended).toBe(false)
    await tick(1000)
    await waitFor(() => expect(result.current.runId).toBeNull())
    expect(result.current.run).toBeNull()
    expect(result.current.ended).toBe(true)
  })

  it('a lesson that starts again after ending is no longer ended', async () => {
    const q = script([
      state({ run_id: 1, run: run(1), me: me() }),
      state({ run_id: null }),
      state({ run_id: 2, run: run(2, 0, 'Second'), me: me() }),
    ])
    const { result } = renderHook(() => useStudentPoll())
    await waitFor(() => expect(result.current.runId).toBe(1))
    await tick(1000)
    await waitFor(() => expect(result.current.ended).toBe(true))
    await tick(1000)
    await waitFor(() => expect(result.current.run?.title).toBe('Second'))
    expect(result.current.ended).toBe(false)
    expect(q[2]).toEqual({ run_rev: '-1', me_rev: '-1' })
  })

  it('goes offline after two failures in a row and recovers on the next answer', async () => {
    const q = script(['fail', 'fail', state({ run_id: null })])
    const { result } = renderHook(() => useStudentPoll())
    await waitFor(() => expect(q.length).toBe(1))
    await tick(1000)
    await waitFor(() => expect(q.length).toBe(2))
    await waitFor(() => expect(result.current.offline).toBe(true))
    await tick(1000)
    await waitFor(() => expect(q.length).toBe(3))
    await waitFor(() => expect(result.current.offline).toBe(false))
  })

  it('one failure alone is not offline', async () => {
    const q = script(['fail', state({ run_id: null })])
    const { result } = renderHook(() => useStudentPoll())
    await waitFor(() => expect(q.length).toBe(1))
    await tick(100)
    expect(result.current.offline).toBe(false)
  })

  it('polls every 4 s while the tab is hidden', async () => {
    const q = script([state({ run_id: null })])
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    renderHook(() => useStudentPoll())
    await waitFor(() => expect(q.length).toBe(1))
    await tick(1500)
    expect(q.length).toBe(1)
    await tick(3000)
    await waitFor(() => expect(q.length).toBe(2))
  })

  it('takes the server clock offset from server_time', async () => {
    script([state({ run_id: null, server_time: new Date(Date.now() + 60_000).toISOString() })])
    const { result } = renderHook(() => useStudentPoll())
    await waitFor(() => expect(result.current.serverOffsetMs).toBeGreaterThan(55_000))
  })

  it('apply() folds in a write response, and never rolls back to an older one', async () => {
    script([state({ run_id: 1, run: run(1), me: me(1, 0) })])
    const { result } = renderHook(() => useStudentPoll())
    await waitFor(() => expect(result.current.me?.rev).toBe(1))
    act(() => result.current.apply({ me: me(3, 2) }))
    expect(result.current.me?.position).toBe(2)
    act(() => result.current.apply({ me: me(2, 1) }))
    expect(result.current.me?.position).toBe(2)
  })

  it('stops polling after a 401', async () => {
    const q = script([401])
    renderHook(() => useStudentPoll())
    await waitFor(() => expect(q.length).toBe(1))
    await tick(5000)
    expect(q.length).toBe(1)
  })
})
