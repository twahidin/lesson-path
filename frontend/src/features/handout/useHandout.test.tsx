import { act, renderHook, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { setStudentToken } from '../../lib/auth'
import { readDraft, writeDraft } from '../../lib/drafts'
import type { RunSnapshot } from '../../lib/types'
import { studentHandout } from '../../test/fixtures'
import { ORIGIN, server } from '../../test/msw'
import type { StudentHandoutData } from './types'
import { useHandout } from './useHandout'

const runOf = (over: Partial<RunSnapshot> = {}): RunSnapshot => ({
  id: 9, rev: 0, status: 'live', title: 'Loops', current_step: 0, current_slide: 0,
  stretch: null, timer: null, steps: [], slides: [], handout: { version: 1 }, answers_released: false,
  ...over,
})

interface Post {
  client: string
  answers: { blank_id: number; value: string; seq: number }[]
  keepalive: boolean
  authorization: string | null
}
type Reply = 'error' | number | { saved: number[]; ignored: number[] }

interface World {
  handout: StudentHandoutData
  gets: number
  posts: Post[]
  /** What successive POSTs answer; a 200 saving everything sent once they run out. */
  replies: Reply[]
  /** While set, a POST waits for it before answering. */
  hold: Promise<void> | null
  /** While set, a GET waits for it, then answers what `handout` holds by then. */
  holdGet: Promise<void> | null
  /** GETs and POSTs, in the order they arrived. */
  log: string[]
}

function serve(over: Partial<World> = {}): World {
  const world: World = {
    handout: studentHandout, gets: 0, posts: [], replies: [], hold: null, holdGet: null, log: [], ...over,
  }
  server.use(
    http.get(`${ORIGIN}/api/student/handout`, async () => {
      world.gets += 1
      world.log.push('GET')
      const hold = world.holdGet
      if (hold) await hold
      return HttpResponse.json(world.handout)
    }),
    http.post(`${ORIGIN}/api/student/handout/answers`, async ({ request }) => {
      const body = (await request.json()) as Omit<Post, 'keepalive' | 'authorization'>
      world.posts.push({
        ...body, keepalive: request.keepalive, authorization: request.headers.get('authorization'),
      })
      world.log.push('POST')
      const hold = world.hold
      if (hold) await hold
      const reply = world.replies.shift()
      if (reply === 'error') return HttpResponse.error()
      if (typeof reply === 'number') return HttpResponse.json({ detail: 'refused' }, { status: reply })
      return HttpResponse.json(reply ?? { saved: body.answers.map((a) => a.blank_id), ignored: [] })
    }),
  )
  return world
}

const tick = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms) })
const sent = (p: Post) => p.answers.map((a) => [a.blank_id, a.value])

async function mount(run: RunSnapshot = runOf()) {
  const hook = renderHook(({ r }) => useHandout(r), { initialProps: { r: run } })
  await waitFor(() => expect(hook.result.current.data).not.toBeNull())
  return hook
}

beforeEach(() => {
  setStudentToken('s')
  vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })
})
afterEach(() => {
  vi.useRealTimers()
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
})

describe('useHandout: loading', () => {
  it('loads the handout with the student\'s saved answers', async () => {
    const world = serve({ handout: { ...studentHandout, answers: { 30: 'for' } } })
    const { result } = await mount()
    expect(result.current.data?.sections.map((s) => s.heading)).toEqual(['Loops', 'Functions'])
    expect(result.current.values).toEqual({ 30: 'for', 31: '' })
    expect(result.current.status).toBe('saved')
    expect(world.gets).toBe(1)
  })

  it('asks for nothing when the run has no handout', async () => {
    const world = serve()
    const { result } = renderHook(() => useHandout(runOf({ handout: null })))
    await tick(3000)
    expect(result.current.data).toBeNull()
    expect(world.gets).toBe(0)
  })

  it('fetches again when the handout\'s version or the release changes, and not on a new rev', async () => {
    const world = serve()
    const { rerender } = await mount()
    rerender({ r: runOf({ rev: 5 }) })
    await tick(1500)
    expect(world.gets).toBe(1)
    rerender({ r: runOf({ rev: 6, handout: { version: 2 } }) })
    await waitFor(() => expect(world.gets).toBe(2))
    rerender({ r: runOf({ rev: 7, handout: { version: 2 }, answers_released: true }) })
    await waitFor(() => expect(world.gets).toBe(3))
  })

  it('a blank typed in while the handout is fetched again keeps what was typed', async () => {
    let releaseGet = () => {}
    const world = serve()
    const { result, rerender } = await mount()
    world.holdGet = new Promise<void>((r) => { releaseGet = r })
    rerender({ r: runOf({ rev: 1, handout: { version: 2 } }) })
    await waitFor(() => expect(world.gets).toBe(2)) // on its way, slowly
    act(() => result.current.setValue(30, 'typed'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    await waitFor(() => expect(readDraft(9, 30)).toBeNull()) // saved, so the draft is gone
    // the GET answers what the server held before the save
    world.handout = { ...studentHandout, version: 2 }
    world.holdGet = null
    releaseGet()
    await waitFor(() => expect(result.current.data?.version).toBe(2))
    expect(result.current.values[30]).toBe('typed')
    await tick(3000)
    expect(world.posts).toHaveLength(1)
  })

  it('a draft present at mount is shown and sent', async () => {
    writeDraft(9, 30, 'draft')
    const world = serve({ handout: { ...studentHandout, answers: { 30: 'server', 31: 'kept' } } })
    const { result } = await mount()
    expect(result.current.values).toEqual({ 30: 'draft', 31: 'kept' })
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    expect(sent(world.posts[0])).toEqual([[30, 'draft']])
    await waitFor(() => expect(readDraft(9, 30)).toBeNull())
  })

  it('a draft that equals the saved answer is cleared, not sent', async () => {
    writeDraft(9, 30, 'same')
    const world = serve({ handout: { ...studentHandout, answers: { 30: 'same' } } })
    const { result } = await mount()
    expect(result.current.values[30]).toBe('same')
    expect(readDraft(9, 30)).toBeNull()
    await tick(2000)
    expect(world.posts).toHaveLength(0)
  })

  it('a draft left at a released load is not shown, but is sent once, then the results fetched again', async () => {
    // a reload inside the grace after the release, with a value that never saved
    writeDraft(9, 30, 'late')
    writeDraft(9, 31, 'def') // equals the saved answer: nothing to send
    const world = serve({
      handout: {
        ...studentHandout, answers: { 30: 'for', 31: 'def' }, released: true,
        results: { 30: { correct: true, accepted: ['for'] }, 31: { correct: true, accepted: ['def'] } },
      },
    })
    const { result } = await mount(runOf({ answers_released: true }))
    expect(result.current.values[30]).toBe('for') // the released view shows what was marked
    expect(result.current.locked).toBe(true)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    expect(sent(world.posts[0])).toEqual([[30, 'late']])
    expect(readDraft(9, 31)).toBeNull()
    await waitFor(() => expect(world.gets).toBe(2)) // what it saved is marked: fetch the results
    expect(readDraft(9, 30)).toBeNull()
    act(() => result.current.setValue(31, 'x'))
    await tick(3000)
    expect(world.posts).toHaveLength(1)
    expect(world.gets).toBe(2)
    expect(result.current.values[31]).toBe('def')
  })

  it('a draft left at a released load that the grace no longer takes is dropped', async () => {
    writeDraft(9, 30, 'late')
    const world = serve({
      replies: [409],
      handout: {
        ...studentHandout, answers: { 30: 'for' }, released: true,
        results: { 30: { correct: true, accepted: ['for'] }, 31: { correct: false, accepted: ['def'] } },
      },
    })
    await mount(runOf({ answers_released: true }))
    await waitFor(() => expect(world.posts).toHaveLength(1))
    await waitFor(() => expect(readDraft(9, 30)).toBeNull())
    await tick(3000)
    expect(world.posts).toHaveLength(1)
  })
})

describe('useHandout: the release', () => {
  const releasedView = (answers: Record<string, string> = {}): StudentHandoutData => ({
    ...studentHandout, answers, released: true,
    results: { 30: { correct: false, accepted: ['for'] }, 31: { correct: false, accepted: ['def'] } },
  })

  it('a key fixed after the release (a new version) fetches the results again, and sends nothing', async () => {
    const world = serve({ handout: releasedView({ 30: 'while' }) })
    const { result, rerender } = await mount(runOf({ answers_released: true }))
    expect(result.current.data?.results?.['30']).toEqual({ correct: false, accepted: ['for'] })
    world.handout = {
      ...releasedView({ 30: 'while' }), version: 2,
      results: { 30: { correct: true, accepted: ['for', 'while'] }, 31: { correct: false, accepted: ['def'] } },
    }
    rerender({ r: runOf({ rev: 1, handout: { version: 2 }, answers_released: true }) })
    await waitFor(() => expect(result.current.data?.version).toBe(2))
    expect(result.current.data?.results?.['30']).toEqual({ correct: true, accepted: ['for', 'while'] })
    expect(result.current.values[30]).toBe('while')
    expect(result.current.locked).toBe(true)
    await tick(3000)
    expect(world.gets).toBe(2)
    expect(world.posts).toHaveLength(0)
  })

  it('from the moment the poll sees it, typing is refused and the handout is locked', async () => {
    let releaseGet = () => {}
    const world = serve()
    const { result, rerender } = await mount()
    expect(result.current.locked).toBe(false)
    world.holdGet = new Promise<void>((r) => { releaseGet = r })
    world.handout = releasedView()
    rerender({ r: runOf({ rev: 1, answers_released: true }) })
    await waitFor(() => expect(world.gets).toBe(2)) // the released handout is on its way
    expect(result.current.locked).toBe(true)
    expect(result.current.data?.released).toBe(false) // not landed yet
    act(() => result.current.setValue(30, 'too late'))
    expect(result.current.values[30]).toBe('')
    expect(readDraft(9, 30)).toBeNull()
    await tick(2000)
    expect(world.posts).toHaveLength(0)
    world.holdGet = null
    releaseGet()
    await waitFor(() => expect(result.current.data?.released).toBe(true))
    expect(result.current.locked).toBe(true)
  })

  it('a save waiting to retry is sent at once, before the released handout is fetched', async () => {
    const world = serve({ replies: ['error'] })
    const { result, rerender } = await mount()
    act(() => result.current.setValue(30, 'a'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    await waitFor(() => expect(result.current.status).toBe('offline')) // a retry is 2 s away
    world.handout = releasedView({ 30: 'a' })
    rerender({ r: runOf({ rev: 1, answers_released: true }) })
    await waitFor(() => expect(world.gets).toBe(2)) // well inside the 2 s
    expect(world.log).toEqual(['GET', 'POST', 'POST', 'GET'])
    expect(sent(world.posts[1])).toEqual([[30, 'a']])
    await tick(3000)
    expect(world.posts).toHaveLength(2)
    expect(readDraft(9, 30)).toBeNull()
  })

  it('when that send fails too, the released load sends the unsent value once more, then stops', async () => {
    const world = serve({ replies: ['error', 'error'] })
    const { result, rerender } = await mount()
    act(() => result.current.setValue(30, 'a'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    await waitFor(() => expect(result.current.status).toBe('offline'))
    world.handout = releasedView()
    rerender({ r: runOf({ rev: 1, answers_released: true }) })
    await waitFor(() => expect(world.posts).toHaveLength(3))
    expect(sent(world.posts[2])).toEqual([[30, 'a']])
    await waitFor(() => expect(world.gets).toBe(3)) // it saved: fetch the results again
    expect(world.log).toEqual(['GET', 'POST', 'POST', 'GET', 'POST', 'GET'])
    await tick(20000)
    expect(world.posts).toHaveLength(3)
  })
})

describe('useHandout: saving', () => {
  it('three changes within a second send one POST with the last value', async () => {
    const world = serve()
    const { result } = await mount()
    act(() => result.current.setValue(30, 'f'))
    await tick(300)
    act(() => result.current.setValue(30, 'fo'))
    await tick(300)
    act(() => result.current.setValue(30, 'for'))
    expect(result.current.values[30]).toBe('for')
    expect(readDraft(9, 30)).toBe('for')
    expect(result.current.status).toBe('saving')
    expect(world.posts).toHaveLength(0)
    await tick(500)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    expect(world.posts[0].answers).toEqual([{ blank_id: 30, value: 'for', seq: expect.any(Number) }])
    expect(world.posts[0].keepalive).toBe(false)
    expect(world.posts[0].authorization).toBe('Bearer s')
    await waitFor(() => expect(result.current.status).toBe('saved'))
    expect(readDraft(9, 30)).toBeNull()
    await tick(3000)
    expect(world.posts).toHaveLength(1)
  })

  it('a change while a POST is in flight goes in the next one', async () => {
    let release = () => {}
    const world = serve({ hold: new Promise<void>((r) => { release = r }) })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    act(() => result.current.setValue(30, 'ab'))
    act(() => result.current.setValue(31, 'b'))
    await tick(2000)
    expect(world.posts).toHaveLength(1) // one at a time
    world.hold = null
    release()
    await tick(10)
    await waitFor(() => expect(world.posts).toHaveLength(2))
    expect(sent(world.posts[0])).toEqual([[30, 'a']])
    expect(sent(world.posts[1])).toEqual([[30, 'ab'], [31, 'b']])
    // The first POST saved 'a', but the draft holds 'ab' by then, so it was kept until the second.
    await waitFor(() => expect(result.current.status).toBe('saved'))
    expect(readDraft(9, 30)).toBeNull()
  })

  it('a save clears a draft only while the draft still holds the value that was sent', async () => {
    let releaseFirst = () => {}
    let releaseSecond = () => {}
    const world = serve({ hold: new Promise<void>((r) => { releaseFirst = r }) })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    act(() => result.current.setValue(30, 'ab'))
    world.hold = new Promise<void>((r) => { releaseSecond = r }) // the second POST waits
    releaseFirst()
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(2))
    // the first POST saved 'a'; the draft holds 'ab', so it stays
    expect(readDraft(9, 30)).toBe('ab')
    world.hold = null
    releaseSecond()
    await waitFor(() => expect(readDraft(9, 30)).toBeNull())
  })

  it('every request carries the same client, and a rising seq', async () => {
    const world = serve()
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    act(() => result.current.setValue(30, 'ab'))
    act(() => result.current.setValue(31, 'c'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(2))
    const [a, b] = world.posts
    expect(a.client).toMatch(/^[A-Za-z0-9_-]{8,64}$/)
    expect(b.client).toBe(a.client)
    expect(sessionStorage.getItem('tlp.client')).toBe(a.client)
    const seqs = [...a.answers, ...b.answers].map((x) => x.seq)
    expect(seqs).toEqual([...seqs].sort((x, y) => x - y))
    expect(new Set(seqs).size).toBe(seqs.length)
  })

  it('a blank listed in ignored keeps its draft; one listed in saved loses it', async () => {
    const world = serve({ replies: [{ saved: [31], ignored: [30] }] })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    act(() => result.current.setValue(31, 'b'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    await waitFor(() => expect(readDraft(9, 31)).toBeNull())
    expect(readDraft(9, 30)).toBe('a')
    await tick(3000)
    expect(world.posts).toHaveLength(1) // an ignored blank is not sent again
  })

  it('sends at most 100 blanks in one POST', async () => {
    const many = Array.from({ length: 120 }, (_, i) => ({ id: 100 + i, code: false }))
    const world = serve({ handout: { ...studentHandout, blanks: many } })
    const { result } = await mount()
    act(() => { for (const b of many) result.current.setValue(b.id, 'x') })
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    expect(world.posts[0].answers).toHaveLength(100)
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(2))
    expect(world.posts[1].answers).toHaveLength(20)
  })
})

describe('useHandout: failures', () => {
  it('a network error retries after 2 s and shows offline until it is saved', async () => {
    const world = serve({ replies: ['error'] })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    await waitFor(() => expect(result.current.status).toBe('offline'))
    await tick(1800)
    expect(world.posts).toHaveLength(1)
    await tick(300)
    await waitFor(() => expect(world.posts).toHaveLength(2))
    expect(sent(world.posts[1])).toEqual([[30, 'a']])
    await waitFor(() => expect(result.current.status).toBe('saved'))
  })

  it('retries after 2, 4 and 8 s, then every 15 s; a 500 counts as a failure', async () => {
    const world = serve({ replies: ['error', 500, 'error', 'error', 'error'] })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    // Milliseconds after the change: the first save at 1 s, then each retry 2, 4, 8, 15, 15 s
    // after the failure before it.
    let now = 0
    const to = async (t: number) => { await tick(t - now); now = t }
    const due = [1000, 3000, 7000, 15000, 30000, 45000]
    for (const [i, t] of due.entries()) {
      await to(t - 500)
      expect(world.posts).toHaveLength(i)
      await to(t + 500)
      await waitFor(() => expect(world.posts).toHaveLength(i + 1))
    }
    await waitFor(() => expect(result.current.status).toBe('saved'))
  })

  it('a 409 stops sending, clears the drafts and fetches the handout again', async () => {
    const world = serve({ replies: [409] })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    act(() => result.current.setValue(31, 'b'))
    world.handout = {
      ...studentHandout, released: true,
      results: { 30: { correct: false, accepted: ['for'] }, 31: { correct: false, accepted: ['def'] } },
    }
    await tick(1000)
    await waitFor(() => expect(world.gets).toBe(2))
    expect(readDraft(9, 30)).toBeNull()
    expect(readDraft(9, 31)).toBeNull()
    await waitFor(() => expect(result.current.data?.released).toBe(true))
    expect(result.current.locked).toBe(true)
    act(() => result.current.setValue(30, 'again'))
    await tick(3000)
    expect(world.posts).toHaveLength(1)
  })

  it('a 409 while the lesson is still shown locks the handout', async () => {
    const world = serve({ replies: [409] })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    // the lesson ended more than 10 s ago: the handout can no longer be fetched either
    server.use(http.get(`${ORIGIN}/api/student/handout`, () => {
      world.gets += 1
      return HttpResponse.json({ detail: "There's no live lesson right now" }, { status: 409 })
    }))
    await tick(1000)
    await waitFor(() => expect(world.gets).toBe(2))
    expect(result.current.locked).toBe(true)
    expect(result.current.data?.released).toBe(false)
  })

  it('a 422 drops the blank the handout no longer has and sends the rest again', async () => {
    const world = serve({ replies: [422] })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    act(() => result.current.setValue(31, 'b'))
    // the teacher turned blank 31 back into text while the save was on its way
    world.handout = { ...studentHandout, version: 2, blanks: [{ id: 30, code: false }] }
    await tick(1000)
    await waitFor(() => expect(world.gets).toBe(2))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(2))
    expect(sent(world.posts[1])).toEqual([[30, 'a']])
    expect(readDraft(9, 31)).toBeNull()
    await waitFor(() => expect(readDraft(9, 30)).toBeNull())
  })

  it('a 422 that dropping nothing can cure is not sent again', async () => {
    const world = serve({ replies: [422] })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    await tick(1000)
    await waitFor(() => expect(world.gets).toBe(2))
    await tick(5000)
    expect(world.posts).toHaveLength(1)
    // a new change is sent as usual
    act(() => result.current.setValue(31, 'b'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(2))
    expect(sent(world.posts[1])).toEqual([[31, 'b']])
  })
})

describe('useHandout: leaving and releasing', () => {
  it('pagehide sends at once, with keepalive', async () => {
    const world = serve()
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    act(() => { window.dispatchEvent(new Event('pagehide')) })
    await waitFor(() => expect(world.posts).toHaveLength(1))
    expect(world.posts[0].keepalive).toBe(true)
    expect(world.posts[0].authorization).toBe('Bearer s')
    expect(sent(world.posts[0])).toEqual([[30, 'a']])
    await tick(3000)
    expect(world.posts).toHaveLength(1)
  })

  it('hiding the page sends at once, with keepalive, what is in flight as well', async () => {
    let release = () => {}
    const world = serve({ hold: new Promise<void>((r) => { release = r }) })
    const { result } = await mount()
    act(() => result.current.setValue(30, 'a'))
    await tick(1000)
    await waitFor(() => expect(world.posts).toHaveLength(1))
    act(() => result.current.setValue(31, 'b'))
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' })
    act(() => { document.dispatchEvent(new Event('visibilitychange')) })
    await waitFor(() => expect(world.posts).toHaveLength(2))
    expect(world.posts[1].keepalive).toBe(true)
    expect(sent(world.posts[1])).toEqual([[30, 'a'], [31, 'b']])
    world.hold = null
    release()
    await waitFor(() => expect(result.current.status).toBe('saved'))
  })

  it('unmounting sends what is still waiting', async () => {
    const world = serve()
    const { result, unmount } = await mount()
    act(() => result.current.setValue(30, 'last'))
    unmount()
    await waitFor(() => expect(world.posts).toHaveLength(1))
    expect(sent(world.posts[0])).toEqual([[30, 'last']])
  })

  it('on release, what is waiting is sent before the handout is fetched again', async () => {
    const world = serve()
    const { result, rerender } = await mount()
    act(() => result.current.setValue(30, 'a'))
    rerender({ r: runOf({ rev: 1, answers_released: true }) })
    await waitFor(() => expect(world.gets).toBe(2))
    expect(world.log).toEqual(['GET', 'POST', 'GET'])
  })
})
