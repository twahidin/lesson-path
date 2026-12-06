import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../lib/api'
import type { StepReport } from '../../lib/types'
import { createReporter, type SendReport } from './reporter'

type Call = [number, StepReport, RequestInit | undefined]

function setVisibility(state: 'visible' | 'hidden') {
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: state })
  document.dispatchEvent(new Event('visibilitychange'))
}

const reporters: { dispose(): void }[] = []
function make(send: SendReport) {
  const r = createReporter(5, send)
  reporters.push(r)
  return r
}
const ok = () => vi.fn<SendReport>(async () => {})
const bodies = (send: ReturnType<typeof ok>) => (send.mock.calls as Call[]).map((c) => c[1])
const advance = (ms: number) => vi.advanceTimersByTimeAsync(ms)

beforeEach(() => {
  vi.useFakeTimers()
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
})
afterEach(() => {
  for (const r of reporters.splice(0)) r.dispose()
  vi.useRealTimers()
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
})

describe('createReporter', () => {
  it('30 progress calls within a second send one request, with the last value', async () => {
    const send = ok()
    const r = make(send)
    for (let i = 1; i <= 30; i += 1) {
      r.progress(i / 30)
      await advance(30)
    }
    expect(send).not.toHaveBeenCalled()
    await advance(100)
    expect(send).toHaveBeenCalledTimes(1)
    const [stepId, body, init] = send.mock.calls[0] as Call
    expect(stepId).toBe(5)
    expect(body.progress).toBe(1)
    expect(body).not.toHaveProperty('score')
    expect(body).not.toHaveProperty('events')
    expect(init).toBeUndefined()
    await advance(5000)
    expect(send).toHaveBeenCalledTimes(1)
  })

  it('keeps the last score and sends completed once', async () => {
    const send = ok()
    const r = make(send)
    r.score(3, 10)
    r.score(7, 10)
    await advance(1000)
    expect(bodies(send)[0].score).toEqual({ points: 7, max: 10 })
    expect(bodies(send)[0]).not.toHaveProperty('completed')
  })

  it('complete() sends at once', async () => {
    const send = ok()
    const r = make(send)
    r.progress(0.5)
    r.complete()
    expect(send).toHaveBeenCalledTimes(1)
    expect(bodies(send)[0]).toMatchObject({ progress: 0.5, completed: true })
    // a later complete() is throttled like any other call
    await advance(10)
    r.complete()
    expect(send).toHaveBeenCalledTimes(1)
    await advance(990)
    expect(send).toHaveBeenCalledTimes(2)
    expect(bodies(send)[1]).toMatchObject({ completed: true })
  })

  it('a page calling complete() in a loop sends about once a second', async () => {
    const send = ok()
    const r = make(send)
    for (let i = 0; i < 50; i += 1) {
      r.complete()
      await advance(20)
    }
    expect(send.mock.calls.length).toBeLessThanOrEqual(2)
    expect(send.mock.calls.length).toBeGreaterThanOrEqual(1)
  })

  it('complete() in a loop while offline keeps to the retry schedule', async () => {
    const send = vi.fn<SendReport>().mockRejectedValue(new TypeError('offline'))
    const r = make(send)
    for (let i = 0; i < 300; i += 1) {
      r.complete()
      await advance(20)
    }
    // 6 s of calls: the first at once, then retries after 1, 2 and 4 s
    expect(send.mock.calls.length).toBeLessThanOrEqual(4)
  })

  it('complete() while a request is in flight goes as soon as it is answered', async () => {
    let answer!: () => void
    const send = vi.fn<SendReport>()
      .mockImplementationOnce(() => new Promise<void>((r) => { answer = r }))
      .mockImplementation(async () => {})
    const r = make(send)
    r.progress(0.2)
    await advance(1000)
    expect(send).toHaveBeenCalledTimes(1)
    r.complete()
    expect(send).toHaveBeenCalledTimes(1) // one request in flight
    answer()
    await advance(0)
    expect(send).toHaveBeenCalledTimes(2)
    expect(bodies(send)[1]).toMatchObject({ completed: true })
  })

  it('120 events send 50, then 50, with dropped: 20', async () => {
    const send = ok()
    const r = make(send)
    for (let i = 0; i < 120; i += 1) r.event('step', { i })
    await advance(1000)
    expect(send).toHaveBeenCalledTimes(1)
    const first = bodies(send)[0]
    expect(first.events).toHaveLength(50)
    expect(first.events?.[0]).toEqual({ name: 'step', data: { i: 0 } })
    expect(first.events?.[49]).toEqual({ name: 'step', data: { i: 49 } })
    expect(first.dropped).toBe(20)
    await advance(1000)
    expect(send).toHaveBeenCalledTimes(2)
    const second = bodies(send)[1]
    expect(second.events?.map((e) => (e.data as { i: number }).i)).toEqual(
      Array.from({ length: 50 }, (_, k) => 50 + k))
    expect(second).not.toHaveProperty('dropped')
    await advance(1000)
    expect(send).toHaveBeenCalledTimes(2)
  })

  it('counts an event refused before it reached the reporter into dropped', async () => {
    const send = ok()
    const r = make(send)
    r.dropped()
    r.dropped()
    await advance(1000)
    expect(bodies(send)[0].dropped).toBe(2)
  })

  it('sends at most once a second, one request in flight', async () => {
    let answer!: () => void
    const send = vi.fn<SendReport>()
      .mockImplementationOnce(() => new Promise<void>((r) => { answer = r }))
      .mockImplementation(async () => {})
    const r = make(send)
    r.progress(0.1)
    await advance(1000)
    r.progress(0.2)
    await advance(3000)
    expect(send).toHaveBeenCalledTimes(1) // the first is still unanswered
    answer()
    await advance(0)
    expect(send).toHaveBeenCalledTimes(2)
    expect(bodies(send)[1].progress).toBe(0.2)
    r.progress(0.3)
    await advance(999)
    expect(send).toHaveBeenCalledTimes(2)
    await advance(1)
    expect(send).toHaveBeenCalledTimes(3)
  })

  it('pagehide sends with keepalive: true', () => {
    const send = ok()
    const r = make(send)
    r.progress(0.3)
    window.dispatchEvent(new Event('pagehide'))
    expect(send).toHaveBeenCalledTimes(1)
    const [, body, init] = send.mock.calls[0] as Call
    expect(body.progress).toBe(0.3)
    expect(init).toEqual({ keepalive: true })
  })

  it('a page going hidden sends what it holds with keepalive', () => {
    const send = ok()
    const r = make(send)
    r.event('tap', null)
    setVisibility('hidden')
    expect(send).toHaveBeenCalledTimes(1)
    expect((send.mock.calls[0] as Call)[2]).toEqual({ keepalive: true })
  })

  it('a keepalive send stays under the browser limit; the rest goes later', async () => {
    const send = ok()
    const r = make(send)
    for (let i = 0; i < 50; i += 1) r.event('big', { text: 'x'.repeat(2000), i })
    window.dispatchEvent(new Event('pagehide'))
    expect(send).toHaveBeenCalledTimes(1)
    const kept = bodies(send)[0].events ?? []
    expect(kept.length).toBeGreaterThan(0)
    expect(JSON.stringify(bodies(send)[0]).length).toBeLessThan(32 * 1024)
    await advance(1000)
    const all = bodies(send).flatMap((b) => b.events ?? []).map((e) => (e.data as { i: number }).i)
    expect(all).toEqual(Array.from({ length: 50 }, (_, k) => k))
  })

  it('events that do not fit the last keepalive report are counted into its dropped', () => {
    const send = ok()
    const r = make(send)
    for (let i = 0; i < 50; i += 1) r.event('big', { text: 'x'.repeat(2000), i })
    r.dispose()
    expect(send).toHaveBeenCalledTimes(1)
    const body = bodies(send)[0]
    expect(body.events?.length).toBeGreaterThan(0)
    expect((body.events?.length ?? 0) + (body.dropped ?? 0)).toBe(50)
  })

  it('dispose sends what it holds with keepalive, then nothing more', async () => {
    const send = ok()
    const r = make(send)
    r.score(1, 2)
    r.dispose()
    expect(send).toHaveBeenCalledTimes(1)
    expect(send.mock.calls[0]).toEqual([5, { score: { points: 1, max: 2 } }, { keepalive: true }])
    r.progress(0.9)
    await advance(60_000)
    window.dispatchEvent(new Event('pagehide'))
    expect(send).toHaveBeenCalledTimes(1)
  })

  it('a failed send is retried with the held data, and a newer progress wins', async () => {
    const send = vi.fn<SendReport>()
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockImplementation(async () => {})
    const r = make(send)
    r.progress(0.4)
    r.score(2, 3)
    r.event('a', { n: 1 })
    r.dropped()
    await advance(1000)
    expect(send).toHaveBeenCalledTimes(1)
    r.event('b', { n: 2 })
    r.progress(0.6)
    await advance(1000)
    expect(send).toHaveBeenCalledTimes(2)
    const retry = bodies(send)[1]
    expect(retry.progress).toBe(0.6)
    expect(retry.score).toEqual({ points: 2, max: 3 })
    expect(retry.events).toEqual([{ name: 'a', data: { n: 1 } }, { name: 'b', data: { n: 2 } }])
    expect(retry.dropped).toBe(1)
  })

  it('a server error (5xx) keeps what it held, like the network', async () => {
    const send = vi.fn<SendReport>()
      .mockRejectedValueOnce(new ApiError(503, 'busy'))
      .mockImplementation(async () => {})
    const r = make(send)
    r.complete()
    await advance(1000)
    expect(send).toHaveBeenCalledTimes(2)
    expect(bodies(send)[1].completed).toBe(true)
  })

  it('a 409 drops what it held, with no warning', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const send = vi.fn<SendReport>()
      .mockRejectedValueOnce(new ApiError(409, "That step isn't open right now"))
      .mockImplementation(async () => {})
    const r = make(send)
    r.progress(0.5)
    r.event('a', null)
    await advance(1000)
    r.event('b', null)
    await advance(1000)
    expect(send).toHaveBeenCalledTimes(2)
    expect(bodies(send)[1]).not.toHaveProperty('progress')
    expect(bodies(send)[1].events).toEqual([{ name: 'b', data: null }])
    expect(warn).not.toHaveBeenCalled()
    warn.mockRestore()
  })

  it('another 4xx drops what it held with a console warning, instead of retrying it forever', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const send = vi.fn<SendReport>().mockRejectedValue(new ApiError(422, 'seconds: too many'))
    const r = make(send)
    r.progress(0.5)
    await advance(1000)
    expect(warn).toHaveBeenCalledTimes(1)
    expect(String(warn.mock.calls[0].join(' '))).toMatch(/seconds: too many/)
    await advance(10_000)
    expect(send).toHaveBeenCalledTimes(1)
    warn.mockRestore()
  })

  it('a page that makes no calls still sends seconds: 30 after 30 visible seconds, and none while hidden', async () => {
    const send = ok()
    make(send)
    await advance(29_999)
    expect(send).not.toHaveBeenCalled()
    await advance(1)
    expect(send).toHaveBeenCalledTimes(1)
    expect(bodies(send)[0]).toEqual({ seconds: 30 })
    setVisibility('hidden')
    await advance(120_000)
    expect(send).toHaveBeenCalledTimes(1)
    setVisibility('visible')
    await advance(30_000)
    expect(send).toHaveBeenCalledTimes(2)
    expect(bodies(send)[1]).toEqual({ seconds: 30 })
  })

  it('seconds ride along with any other report', async () => {
    const send = ok()
    const r = make(send)
    await advance(12_000)
    r.progress(0.1)
    await advance(1000)
    expect(bodies(send)[0]).toEqual({ progress: 0.1, seconds: 13 })
  })

  it('sends at most 120 seconds a request and carries the rest', async () => {
    const send = vi.fn<SendReport>().mockRejectedValue(new TypeError('offline'))
    make(send)
    await advance(200_000)
    send.mockReset()
    send.mockImplementation(async () => {})
    await advance(60_000)
    const sent = bodies(send).map((b) => b.seconds ?? 0)
    expect(sent.length).toBeGreaterThanOrEqual(2)
    expect(sent[0]).toBe(120)
    expect(sent.every((s) => s >= 1 && s <= 120)).toBe(true)
    // nothing was lost while the network was down
    expect(sent.reduce((a, b) => a + b, 0)).toBeGreaterThanOrEqual(200)
  })

  it('never sends an empty report', async () => {
    const send = ok()
    const r = make(send)
    setVisibility('hidden')
    window.dispatchEvent(new Event('pagehide'))
    r.flush(true)
    r.flush()
    await advance(5000)
    expect(send).not.toHaveBeenCalled()
  })
})
