import { afterEach, describe, expect, it, vi } from 'vitest'
import { attachLessonBridge, type LessonHandlers } from './bridge'

const frames: HTMLIFrameElement[] = []
afterEach(() => {
  for (const f of frames.splice(0)) f.remove()
})

function mount(): HTMLIFrameElement {
  const frame = document.createElement('iframe')
  document.body.appendChild(frame)
  frames.push(frame)
  return frame
}

/** A frame with a bridge; the frame window's postMessage is spied (and kept from delivering). */
function setup(over: Partial<LessonHandlers> = {}) {
  const frame = mount()
  const win = frame.contentWindow!
  const post = vi.spyOn(win, 'postMessage').mockImplementation(() => {})
  const h = {
    progress: vi.fn(),
    score: vi.fn(),
    event: vi.fn(),
    complete: vi.fn(),
    dropped: vi.fn(),
    save: vi.fn(over.save ?? (async () => {})),
    load: vi.fn(over.load ?? (async (): Promise<unknown> => ({ kept: 1 }))),
  }
  const detach = attachLessonBridge(frame, h)
  const send = (data: unknown, source: Window | null = win) =>
    window.dispatchEvent(new MessageEvent('message', { data, source }))
  return { frame, win, post, h, detach, send }
}

/** Lets handlers that resolve at once, and their replies, run. */
const settle = () => new Promise((r) => setTimeout(r, 0))

describe('attachLessonBridge', () => {
  it('ignores a message from another window', async () => {
    const { h, send } = setup()
    const other = mount().contentWindow!
    send({ tlp: 1, call: 'progress', value: 0.2 }, other)
    send({ tlp: 1, call: 'progress', value: 0.3 }, window)
    send({ tlp: 1, call: 'progress', value: 0.4 }, null)
    // The one message from the frame proves the bridge is listening.
    send({ tlp: 1, call: 'progress', value: 0.5 })
    expect(h.progress).toHaveBeenCalledTimes(1)
    expect(h.progress).toHaveBeenCalledWith(0.5)
  })

  it('ignores a wrong tlp, a missing or unknown call, and data that is not an object', () => {
    const { h, post, send } = setup()
    send({ tlp: 2, call: 'progress', value: 0.5 })
    send({ tlp: '1', call: 'progress', value: 0.5 })
    send({ call: 'progress', value: 0.5 })
    send({ tlp: 1, value: 0.5 })
    send({ tlp: 1, call: 'teleport' })
    send({ tlp: 1, call: 'complete ' })
    send('progress')
    send(null)
    send([1, 'progress', 0.5])
    expect(Object.values(h).every((fn) => fn.mock.calls.length === 0)).toBe(true)
    expect(post).not.toHaveBeenCalled()
    send({ tlp: 1, call: 'complete' })
    expect(h.complete).toHaveBeenCalledTimes(1)
  })

  it('clamps progress to 0..1 and drops one that is not a finite number', () => {
    const { h, send } = setup()
    send({ tlp: 1, call: 'progress', value: 5 })
    send({ tlp: 1, call: 'progress', value: -2 })
    send({ tlp: 1, call: 'progress', value: 0.25 })
    for (const value of [Number.NaN, Infinity, '0.5', null, true, undefined]) {
      send({ tlp: 1, call: 'progress', value })
    }
    expect(h.progress.mock.calls).toEqual([[1], [0], [0.25]])
  })

  it('passes a score only with a max above 0 and points from 0 to max', () => {
    const { h, send } = setup()
    send({ tlp: 1, call: 'score', points: 7, max: 10 })
    send({ tlp: 1, call: 'score', points: 0, max: 3 })
    send({ tlp: 1, call: 'score', points: 2.5, max: 2.5 })
    const bad = [
      { points: 1, max: 0 }, { points: 11, max: 10 }, { points: -1, max: 10 },
      { points: Number.NaN, max: 10 }, { points: 1, max: Infinity }, { points: '7', max: 10 },
      { points: 7 }, { max: 10 },
    ]
    for (const b of bad) send({ tlp: 1, call: 'score', ...b })
    expect(h.score.mock.calls).toEqual([[7, 10], [0, 3], [2.5, 2.5]])
  })

  it('forwards an event as a JSON copy of its data, null when it has none', () => {
    const { h, send } = setup()
    const data = { deg: 30, when: new Date(0) }
    send({ tlp: 1, call: 'event', name: 'set_angle', data })
    send({ tlp: 1, call: 'event', name: 'x'.repeat(64) })
    expect(h.event.mock.calls).toEqual([
      ['set_angle', { deg: 30, when: '1970-01-01T00:00:00.000Z' }],
      ['x'.repeat(64), null],
    ])
    expect(h.event.mock.calls[0][1]).not.toBe(data)
    expect(h.dropped).not.toHaveBeenCalled()
  })

  it('does not forward an event with 3 KB of data, a bad name or data that is not JSON: it counts it', () => {
    const { h, send } = setup()
    const cycle: Record<string, unknown> = {}
    cycle.self = cycle
    send({ tlp: 1, call: 'event', name: 'big', data: { text: 'x'.repeat(3 * 1024) } })
    send({ tlp: 1, call: 'event', name: 'multi', data: { text: 'é'.repeat(1100) } }) // 2200 bytes
    send({ tlp: 1, call: 'event', name: '', data: 1 })
    send({ tlp: 1, call: 'event', name: 'x'.repeat(65), data: 1 })
    send({ tlp: 1, call: 'event', name: 42, data: 1 })
    send({ tlp: 1, call: 'event', name: 'cycle', data: cycle })
    send({ tlp: 1, call: 'event', name: 'big int', data: { n: 10n } })
    expect(h.event).not.toHaveBeenCalled()
    expect(h.dropped).toHaveBeenCalledTimes(7)
    // the edge: 2048 bytes of JSON is taken
    send({ tlp: 1, call: 'event', name: 'edge', data: 'x'.repeat(2046) })
    expect(h.event).toHaveBeenCalledTimes(1)
  })

  it('answers save ok, to the frame, with *', async () => {
    const { h, post, send } = setup()
    send({ tlp: 1, id: 'n-1', call: 'save', state: { answers: ['90'] } })
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    expect(h.save).toHaveBeenCalledWith({ answers: ['90'] })
    expect(post).toHaveBeenCalledWith({ tlp: 1, id: 'n-1', ok: true, value: null }, '*')
  })

  it('answers load with the handler value, null for nothing saved', async () => {
    const values: unknown[] = [{ kept: 2 }, undefined]
    const { post, send } = setup({ load: async () => values.shift() })
    send({ tlp: 1, id: 'n-2', call: 'load' })
    send({ tlp: 1, id: 'n-3', call: 'load' })
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    expect(post.mock.calls).toEqual([
      [{ tlp: 1, id: 'n-2', ok: true, value: { kept: 2 } }, '*'],
      [{ tlp: 1, id: 'n-3', ok: true, value: null }, '*'],
    ])
  })

  it('answers a save over 64 KB, or not JSON, with an error and never calls the handler', async () => {
    const { h, post, send } = setup()
    send({ tlp: 1, id: 'big', call: 'save', state: { text: 'x'.repeat(65536) } })
    send({ tlp: 1, id: 'none', call: 'save' })
    send({ tlp: 1, id: 'bigint', call: 'save', state: 10n })
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(3))
    expect(h.save).not.toHaveBeenCalled()
    for (const [reply] of post.mock.calls) {
      expect(reply).toEqual({ tlp: 1, id: expect.any(String), ok: false, error: 'save takes JSON up to 64 KB' })
    }
    // the edge: 65536 bytes of JSON is taken
    send({ tlp: 1, id: 'edge', call: 'save', state: 'x'.repeat(65534) })
    await vi.waitFor(() => expect(h.save).toHaveBeenCalledTimes(1))
  })

  it("answers a handler's refusal with its message", async () => {
    const { post, send } = setup({
      save: async () => { throw new Error('Not saved: this step is closed') },
      load: () => { throw new Error('') },
    })
    send({ tlp: 1, id: 'e1', call: 'save', state: {} })
    send({ tlp: 1, id: 'e2', call: 'load' })
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    const byId = Object.fromEntries(post.mock.calls.map(([m]) => [(m as { id: string }).id, m]))
    expect(byId).toEqual({
      e1: { tlp: 1, id: 'e1', ok: false, error: 'Not saved: this step is closed' },
      e2: { tlp: 1, id: 'e2', ok: false, error: 'The lesson refused that' },
    })
  })

  it('ignores a save or load with no string id: there is nothing to answer', async () => {
    const { h, post, send } = setup()
    send({ tlp: 1, call: 'save', state: {} })
    send({ tlp: 1, id: 7, call: 'load' })
    await settle()
    expect(h.save).not.toHaveBeenCalled()
    expect(h.load).not.toHaveBeenCalled()
    expect(post).not.toHaveBeenCalled()
  })

  it('after detach takes no message, but still answers a call it took before', async () => {
    let finish!: () => void
    const { h, post, send, detach } = setup({ save: () => new Promise<void>((r) => { finish = r }) })
    send({ tlp: 1, id: 'before', call: 'save', state: 1 })
    expect(h.save).toHaveBeenCalledTimes(1)
    detach()
    send({ tlp: 1, id: 'after', call: 'save', state: 2 })
    send({ tlp: 1, call: 'progress', value: 0.5 })
    finish()
    await vi.waitFor(() => expect(post).toHaveBeenCalledTimes(1))
    await settle()
    expect(post).toHaveBeenCalledWith({ tlp: 1, id: 'before', ok: true, value: null }, '*')
    expect(h.save).toHaveBeenCalledTimes(1)
    expect(h.progress).not.toHaveBeenCalled()
  })

  it('500 messages in a burst neither throw nor call save', () => {
    const { h, send } = setup()
    const junk: unknown[] = [
      { tlp: 1, call: 'progress', value: 0.5 },
      { tlp: 1, call: 'score', points: 1, max: 2 },
      { tlp: 1, call: 'event', name: 'tick', data: { n: 1 } },
      { tlp: 1, call: 'event', name: 'big', data: 'x'.repeat(4096) },
      { tlp: 1, call: 'complete' },
      { tlp: 1, call: 'saved', state: {} },
      { tlp: 1, call: 'SAVE', id: 'x', state: {} },
      { tlp: 1, call: { toString: () => 'save' }, id: 'x', state: {} },
      { tlp: 1, call: ['save'], id: 'x', state: {} },
      { tlp: 1, call: 'progress', value: { valueOf: () => 1 } },
      { tlp: 1 }, 'save', 42, [], null,
    ]
    expect(() => {
      for (let i = 0; i < 500; i += 1) send(junk[i % junk.length])
    }).not.toThrow()
    expect(h.save).not.toHaveBeenCalled()
    expect(h.load).not.toHaveBeenCalled()
    const rounds = Math.ceil(500 / junk.length)
    expect(h.progress.mock.calls.length).toBeGreaterThanOrEqual(rounds - 1)
    expect(h.dropped.mock.calls.length).toBeGreaterThanOrEqual(rounds - 1)
  })

  it('a handler that throws does not stop the bridge', () => {
    const { h, send } = setup()
    h.progress.mockImplementationOnce(() => { throw new Error('boom') })
    expect(() => send({ tlp: 1, call: 'progress', value: 0.1 })).not.toThrow()
    send({ tlp: 1, call: 'progress', value: 0.2 })
    expect(h.progress).toHaveBeenLastCalledWith(0.2)
  })
})
