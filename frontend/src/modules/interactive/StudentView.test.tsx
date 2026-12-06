import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { BASE } from '../../lib/api'
import { setStudentToken } from '../../lib/auth'
import type { RunSnapshot, Step } from '../../lib/types'
import { ORIGIN, recordAll, server, type Seen } from '../../test/msw'
import ProjectorView from './ProjectorView'
import StudentView from './StudentView'

const SHA = 'a1'.repeat(32)
const step: Step = {
  id: 21, position: 2, type: 'interactive', title: 'Angles', settings: { file: SHA, name: 'angles.html' },
}
const run = (over: Partial<RunSnapshot> = {}): RunSnapshot => ({
  id: 1, rev: 0, status: 'live', title: 'L', current_step: 0, current_slide: 0, stretch: null,
  timer: null, steps: [step], slides: [], handout: null, answers_released: false, ...over,
})

const frame = (title = 'Angles') => screen.getByTitle(title) as HTMLIFrameElement

/** The frame's postMessage spied (and kept from delivering), and a way to post as the page. */
function wire(f: HTMLIFrameElement) {
  const win = f.contentWindow!
  const post = vi.spyOn(win, 'postMessage').mockImplementation(() => {})
  const send = (data: unknown) =>
    act(() => { window.dispatchEvent(new MessageEvent('message', { data, source: win })) })
  return { post, send }
}

const settle = () => new Promise((r) => setTimeout(r, 20))

let seen: Seen[]
beforeEach(() => {
  setStudentToken('s')
  // Answers anything the page's reporter sends; a test that needs another answer overrides it.
  seen = recordAll()
})
const setVisibility = (value: 'visible' | 'hidden') =>
  Object.defineProperty(document, 'visibilityState', { configurable: true, value })

afterEach(async () => {
  // Unmounting disposes the reporter, which may send what it holds: let it land while the
  // handlers above still answer.
  cleanup()
  setVisibility('visible')
  await settle()
})

describe('interactive StudentView', () => {
  it("the iframe's src and sandbox are exact, with no allow-same-origin", () => {
    render(<StudentView step={step} run={run()} following access="open" />)
    const f = frame()
    expect(f.getAttribute('src')).toBe(`${BASE}/api/interactives/${SHA}`)
    expect(f.getAttribute('sandbox')).toBe('allow-scripts allow-forms allow-modals')
    expect(f.getAttribute('sandbox')).not.toMatch(/allow-same-origin/)
    expect(f).not.toHaveAttribute('allow')
  })

  it('names the frame by the step title, else the file name', () => {
    render(<StudentView step={{ ...step, title: '' }} run={run()} following access="open" />)
    expect(frame('angles.html')).toBeInTheDocument()
  })

  it('says so when the step has no file', () => {
    render(<StudentView step={{ ...step, settings: {} }} run={run()} following access="open" />)
    expect(screen.getByText('This interactive is not available.')).toBeInTheDocument()
    expect(document.querySelector('iframe')).toBeNull()
  })

  it('in review, save resolves with no request', async () => {
    render(<StudentView step={step} run={run({ current_step: 1 })} following={false} access="review" />)
    const { post, send } = wire(frame())
    send({ tlp: 1, id: 'p-1', call: 'save', state: { a: 1 } })
    await waitFor(() => expect(post).toHaveBeenCalledWith({ tlp: 1, id: 'p-1', ok: true, value: null }, '*'))
    send({ tlp: 1, call: 'progress', value: 0.5 })
    send({ tlp: 1, call: 'complete' })
    await settle()
    expect(seen).toEqual([])
  })

  it('in review, load reads the server', async () => {
    const asked: unknown[] = []
    server.use(http.post(`${ORIGIN}/api/student/steps/load`, async ({ request }) => {
      asked.push(await request.json())
      return HttpResponse.json({ state: { answers: ['90'] } })
    }))
    render(<StudentView step={step} run={run({ current_step: 1 })} following={false} access="review" />)
    const { post, send } = wire(frame())
    send({ tlp: 1, id: 'l-1', call: 'load' })
    await waitFor(() => expect(post).toHaveBeenCalledWith(
      { tlp: 1, id: 'l-1', ok: true, value: { answers: ['90'] } }, '*'))
    expect(asked).toEqual([{ step_id: 21 }])
  })

  it('live, save is sent with the step id and answered ok', async () => {
    render(<StudentView step={step} run={run()} following access="open" />)
    const { post, send } = wire(frame())
    send({ tlp: 1, id: 's-1', call: 'save', state: { answers: ['90', ''] } })
    await waitFor(() => expect(post).toHaveBeenCalledWith({ tlp: 1, id: 's-1', ok: true, value: null }, '*'))
    expect(seen.map((s) => [s.method, s.path, s.json])).toEqual([
      ['POST', '/api/student/steps/save', { step_id: 21, state: { answers: ['90', ''] } }],
    ])
  })

  it('live, a 409 answers the save "Not saved: this step is closed"', async () => {
    server.use(http.post(`${ORIGIN}/api/student/steps/save`, () =>
      HttpResponse.json({ detail: "That step isn't open right now" }, { status: 409 })))
    render(<StudentView step={step} run={run()} following access="open" />)
    const { post, send } = wire(frame())
    send({ tlp: 1, id: 's-2', call: 'save', state: {} })
    await waitFor(() => expect(post).toHaveBeenCalledWith(
      { tlp: 1, id: 's-2', ok: false, error: 'Not saved: this step is closed' }, '*'))
  })

  it("live, another refusal answers with the server's reason, and a lost connection says so", async () => {
    let fail = true
    server.use(http.post(`${ORIGIN}/api/student/steps/save`, () => {
      if (fail) { fail = false; return HttpResponse.json({ detail: 'Saved state is over 64 KB' }, { status: 422 }) }
      return HttpResponse.error()
    }))
    render(<StudentView step={step} run={run()} following access="open" />)
    const { post, send } = wire(frame())
    send({ tlp: 1, id: 's-3', call: 'save', state: {} })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    send({ tlp: 1, id: 's-4', call: 'save', state: {} })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2), { timeout: 3000 }) // a second after s-3
    expect(post.mock.calls.map(([m]) => m)).toEqual([
      { tlp: 1, id: 's-3', ok: false, error: 'Saved state is over 64 KB' },
      { tlp: 1, id: 's-4', ok: false, error: "Couldn't reach the server. Try again." },
    ])
  })

  it('live, load reads the server and answers null before any save', async () => {
    server.use(http.post(`${ORIGIN}/api/student/steps/load`, () => HttpResponse.json({ state: null })))
    render(<StudentView step={step} run={run()} following access="open" />)
    const { post, send } = wire(frame())
    send({ tlp: 1, id: 'l-2', call: 'load' })
    await waitFor(() => expect(post).toHaveBeenCalledWith({ tlp: 1, id: 'l-2', ok: true, value: null }, '*'))
  })

  it('live, 20 saves within a second start at most 2 requests, a second apart, the latest last, and all are answered', async () => {
    const bodies: unknown[] = []
    const at: number[] = []
    server.use(http.post(`${ORIGIN}/api/student/steps/save`, async ({ request }) => {
      at.push(Date.now())
      bodies.push(await request.json())
      return new HttpResponse(null, { status: 204 })
    }))
    render(<StudentView step={step} run={run()} following access="open" />)
    const { post, send } = wire(frame())
    for (let i = 0; i < 20; i += 1) {
      send({ tlp: 1, id: `b-${i}`, call: 'save', state: { i } })
      await act(() => new Promise((r) => setTimeout(r, 30))) // each one answered before the next
    }
    await waitFor(() => expect(post).toHaveBeenCalledTimes(20), { timeout: 3000 })
    expect(bodies).toEqual([{ step_id: 21, state: { i: 0 } }, { step_id: 21, state: { i: 19 } }])
    expect(at[1] - at[0]).toBeGreaterThanOrEqual(950)
    expect(post.mock.calls.every(([m]) => (m as { ok: boolean }).ok)).toBe(true)
  })

  it('live, a load after a save that has not gone yet waits for it, and returns what it saved', async () => {
    let stored: unknown = null
    server.use(
      http.post(`${ORIGIN}/api/student/steps/save`, async ({ request }) => {
        const { state } = (await request.json()) as { state: unknown }
        await new Promise((r) => setTimeout(r, 30)) // a slow write
        stored = state
        return new HttpResponse(null, { status: 204 })
      }),
      http.post(`${ORIGIN}/api/student/steps/load`, () => HttpResponse.json({ state: stored })),
    )
    render(<StudentView step={step} run={run()} following access="open" />)
    const { post, send } = wire(frame())
    send({ tlp: 1, id: 's-1', call: 'save', state: { v: 1 } })
    send({ tlp: 1, id: 's-2', call: 'save', state: { v: 2 } }) // waits its turn
    send({ tlp: 1, id: 'l-1', call: 'load' })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(3), { timeout: 3000 })
    const byId = Object.fromEntries(post.mock.calls.map(([m]) => [(m as { id: string }).id, m]))
    expect(byId['l-1']).toEqual({ tlp: 1, id: 'l-1', ok: true, value: { v: 2 } })
  })

  it.each([
    ['the frame goes away', (view: ReturnType<typeof render>) => view.unmount()],
    ['the step turns to review', (view: ReturnType<typeof render>) =>
      view.rerender(<StudentView step={step} run={run({ current_step: 1 })} following access="review" />)],
    // An iPad with its cover closed suspends timers: the save must not wait for the wake.
    ['the page is hidden', () => {
      setVisibility('hidden')
      document.dispatchEvent(new Event('visibilitychange'))
    }],
    ['the page goes away (pagehide)', () => { window.dispatchEvent(new Event('pagehide')) }],
  ])('a save waiting its turn is sent at once when %s', async (_, leave) => {
    const bodies: unknown[] = []
    server.use(http.post(`${ORIGIN}/api/student/steps/save`, async ({ request }) => {
      bodies.push(await request.json())
      return new HttpResponse(null, { status: 204 })
    }))
    const view = render(<StudentView step={step} run={run()} following access="open" />)
    const { send } = wire(frame())
    send({ tlp: 1, id: 's-1', call: 'save', state: { v: 1 } })
    await waitFor(() => expect(bodies).toHaveLength(1))
    send({ tlp: 1, id: 's-2', call: 'save', state: { v: 2 } })
    await settle()
    expect(bodies).toHaveLength(1) // throttled
    act(() => { leave(view) })
    await waitFor(() => expect(bodies).toHaveLength(2), { timeout: 300 })
    expect(bodies[1]).toEqual({ step_id: 21, state: { v: 2 } })
  })

  it.each([
    ['live', 'open', 0],
    ['review', 'review', 1],
] as const)('%s, a burst of 20 loads makes one request, and all 20 are answered with the state', async (_, access, current) => {
    let loads = 0
    let open!: () => void
    const gate = new Promise<void>((r) => { open = r })
    server.use(http.post(`${ORIGIN}/api/student/steps/load`, async () => {
      loads += 1
      await gate
      return HttpResponse.json({ state: { answers: ['90'] } })
    }))
    render(<StudentView step={step} run={run({ current_step: current })} following={access === 'open'} access={access} />)
    const { post, send } = wire(frame())
    for (let i = 0; i < 20; i += 1) send({ tlp: 1, id: `l-${i}`, call: 'load' })
    await waitFor(() => expect(loads).toBe(1))
    open()
    await waitFor(() => expect(post).toHaveBeenCalledTimes(20))
    expect(post.mock.calls.map(([m]) => m)).toEqual(Array.from({ length: 20 }, (_, i) => (
      { tlp: 1, id: `l-${i}`, ok: true, value: { answers: ['90'] } })))
    await settle()
    expect(loads).toBe(1)
  })

  it('live, a load made after a save waits for one follow-up request, shared, rather than the older answer', async () => {
    const answers = [{ v: 1 }, { v: 2 }]
    let loads = 0
    let open!: () => void
    const gate = new Promise<void>((r) => { open = r })
    server.use(http.post(`${ORIGIN}/api/student/steps/load`, async () => {
      const state = answers[loads]
      loads += 1
      if (loads === 1) await gate
      return HttpResponse.json({ state })
    }))
    render(<StudentView step={step} run={run()} following access="open" />)
    const { post, send } = wire(frame())
    send({ tlp: 1, id: 'before', call: 'load' })
    await waitFor(() => expect(loads).toBe(1))
    send({ tlp: 1, id: 'save', call: 'save', state: { v: 2 } })
    send({ tlp: 1, id: 'after-1', call: 'load' })
    send({ tlp: 1, id: 'after-2', call: 'load' })
    open()
    await waitFor(() => expect(post).toHaveBeenCalledTimes(4))
    const byId = Object.fromEntries(post.mock.calls.map(([m]) => [(m as { id: string }).id, m]))
    expect(byId.before).toEqual({ tlp: 1, id: 'before', ok: true, value: { v: 1 } })
    expect(byId['after-1']).toEqual({ tlp: 1, id: 'after-1', ok: true, value: { v: 2 } })
    expect(byId['after-2']).toEqual({ tlp: 1, id: 'after-2', ok: true, value: { v: 2 } })
    await settle()
    expect(loads).toBe(2)
  })

  it('a failed load is answered to every page call that shared it, and the next load asks again', async () => {
    let loads = 0
    server.use(http.post(`${ORIGIN}/api/student/steps/load`, () => {
      loads += 1
      return loads === 1
        ? HttpResponse.json({ detail: "That step isn't open right now" }, { status: 409 })
        : HttpResponse.json({ state: { ok: 1 } })
    }))
    render(<StudentView step={step} run={run()} following access="open" />)
    const { post, send } = wire(frame())
    send({ tlp: 1, id: 'f-1', call: 'load' })
    send({ tlp: 1, id: 'f-2', call: 'load' })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    expect(post.mock.calls.map(([m]) => m)).toEqual([
      { tlp: 1, id: 'f-1', ok: false, error: "That step isn't open right now" },
      { tlp: 1, id: 'f-2', ok: false, error: "That step isn't open right now" },
    ])
    send({ tlp: 1, id: 'f-3', call: 'load' })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(3))
    expect(post).toHaveBeenLastCalledWith({ tlp: 1, id: 'f-3', ok: true, value: { ok: 1 } }, '*')
    expect(loads).toBe(2)
  })

  it('a step turning from live to review first sends what it held, with keepalive, and keeps the page', async () => {
    const view = render(<StudentView step={step} run={run()} following access="open" />)
    const before = frame()
    const { send } = wire(before)
    send({ tlp: 1, call: 'progress', value: 0.5 })
    send({ tlp: 1, call: 'event', name: 'set_angle', data: { deg: 30 } })
    expect(seen).toEqual([])
    view.rerender(<StudentView step={step} run={run({ current_step: 1 })} following access="review" />)
    await waitFor(() => expect(seen).toHaveLength(1))
    expect(seen[0].path).toBe('/api/student/steps/report')
    expect(seen[0].json).toMatchObject({
      step_id: 21, progress: 0.5, events: [{ name: 'set_angle', data: { deg: 30 } }],
    })
    expect(seen[0].raw.keepalive).toBe(true)
    expect(frame()).toBe(before)
    // review now: a progress call is dropped
    send({ tlp: 1, call: 'progress', value: 0.9 })
    view.unmount()
    await settle()
    expect(seen).toHaveLength(1)
  })

  it("re-attaches the bridge on each load event, and still answers a call made before it", async () => {
    let release!: () => void
    server.use(http.post(`${ORIGIN}/api/student/steps/load`, async () => {
      await new Promise<void>((r) => { release = r })
      return HttpResponse.json({ state: { x: 1 } })
    }))
    render(<StudentView step={step} run={run()} following access="open" />)
    const f = frame()
    const { post, send } = wire(f)
    send({ tlp: 1, id: 'l-3', call: 'load' })
    await waitFor(() => expect(release).toBeDefined())
    const add = vi.spyOn(window, 'addEventListener')
    const remove = vi.spyOn(window, 'removeEventListener')
    fireEvent.load(f)
    expect(remove.mock.calls.filter(([type]) => type === 'message')).toHaveLength(1)
    expect(add.mock.calls.filter(([type]) => type === 'message')).toHaveLength(1)
    add.mockRestore()
    remove.mockRestore()
    release()
    await waitFor(() => expect(post).toHaveBeenCalledWith({ tlp: 1, id: 'l-3', ok: true, value: { x: 1 } }, '*'))
    send({ tlp: 1, id: 's-5', call: 'save', state: 1 })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    expect(post).toHaveBeenLastCalledWith({ tlp: 1, id: 's-5', ok: true, value: null }, '*')
  })
})

describe('interactive ProjectorView', () => {
  it('shows the page in preview: save and load use memory, and nothing is sent', async () => {
    render(<ProjectorView step={step} run={run()} />)
    const f = frame()
    expect(f.getAttribute('src')).toBe(`${BASE}/api/interactives/${SHA}`)
    expect(f.getAttribute('sandbox')).toBe('allow-scripts allow-forms allow-modals')
    const { post, send } = wire(f)
    send({ tlp: 1, id: 'm-1', call: 'load' })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    send({ tlp: 1, id: 'm-2', call: 'save', state: { answers: ['180'] } })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    send({ tlp: 1, call: 'progress', value: 1 })
    send({ tlp: 1, call: 'complete' })
    send({ tlp: 1, id: 'm-3', call: 'load' })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(3))
    expect(post.mock.calls.map(([m]) => m)).toEqual([
      { tlp: 1, id: 'm-1', ok: true, value: null },
      { tlp: 1, id: 'm-2', ok: true, value: null },
      { tlp: 1, id: 'm-3', ok: true, value: { answers: ['180'] } },
    ])
    await settle()
    expect(seen).toEqual([])
  })
})
