import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SAVE_EVERY_MS, throttledSaves } from './saves'

/** A write the test answers by hand: `sent` holds each value written, `answer(i)` settles it. */
function manualWrite() {
  const sent: unknown[] = []
  const settle: { resolve(): void; reject(e: unknown): void }[] = []
  const write = (value: unknown) => new Promise<void>((resolve, reject) => {
    sent.push(value)
    settle.push({ resolve, reject })
  })
  return { sent, write, ok: (i: number) => settle[i].resolve(), fail: (i: number, e: unknown) => settle[i].reject(e) }
}

const flush = () => vi.advanceTimersByTimeAsync(0)

beforeEach(() => { vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }) })
afterEach(() => { vi.useRealTimers() })

describe('throttledSaves', () => {
  it('starts at most one write a second, coalesced to the latest value, and answers every caller', async () => {
    const w = manualWrite()
    const saves = throttledSaves(w.write)
    const outcomes: string[] = []
    for (let i = 0; i < 20; i += 1) {
      void saves.save(i).then(() => outcomes.push(`ok ${i}`))
      w.ok(0) // the first write is answered at once: still, nothing more starts this second
      await vi.advanceTimersByTimeAsync(45)
    }
    expect(w.sent).toEqual([0])
    await vi.advanceTimersByTimeAsync(SAVE_EVERY_MS - 20 * 45 - 1)
    expect(w.sent).toEqual([0])
    await vi.advanceTimersByTimeAsync(1)
    expect(w.sent).toEqual([0, 19])
    w.ok(1)
    await flush()
    expect(outcomes).toHaveLength(20)
    expect(new Set(outcomes)).toEqual(new Set(Array.from({ length: 20 }, (_, i) => `ok ${i}`)))
  })

  it('one write at a time: a slow write holds the next until it is answered', async () => {
    const w = manualWrite()
    const saves = throttledSaves(w.write)
    void saves.save('a')
    void saves.save('b')
    await vi.advanceTimersByTimeAsync(5000)
    expect(w.sent).toEqual(['a'])
    w.ok(0)
    await flush()
    expect(w.sent).toEqual(['a', 'b'])
  })

  it('a save after a quiet second goes at once', async () => {
    const w = manualWrite()
    const saves = throttledSaves(w.write)
    void saves.save('a')
    w.ok(0)
    await vi.advanceTimersByTimeAsync(SAVE_EVERY_MS)
    void saves.save('b')
    expect(w.sent).toEqual(['a', 'b'])
  })

  it('a refusal reaches every caller whose value that write carried', async () => {
    const w = manualWrite()
    const saves = throttledSaves(w.write)
    const first = saves.save('a')
    const second = saves.save('b')
    const third = saves.save('c')
    w.ok(0)
    await expect(first).resolves.toBeUndefined()
    await vi.advanceTimersByTimeAsync(SAVE_EVERY_MS)
    w.fail(1, new Error('Not saved: this step is closed'))
    await expect(second).rejects.toThrow('Not saved: this step is closed')
    await expect(third).rejects.toThrow('Not saved: this step is closed')
  })

  it('settled() waits for the save waiting its turn to be sent and answered, either way', async () => {
    const w = manualWrite()
    const saves = throttledSaves(w.write)
    await expect(saves.settled()).resolves.toBeUndefined() // nothing made: at once
    void saves.save('a').catch(() => undefined)
    void saves.save('b').catch(() => undefined)
    let done = false
    void saves.settled().then(() => { done = true })
    w.ok(0)
    await flush()
    expect(done).toBe(false) // 'b' has not gone yet
    await vi.advanceTimersByTimeAsync(SAVE_EVERY_MS)
    expect(w.sent).toEqual(['a', 'b'])
    expect(done).toBe(false) // sent, not answered
    w.fail(1, new Error('offline'))
    await flush()
    expect(done).toBe(true)
  })

  it('flush() sends a waiting save at once, and the throttle holds again after it', async () => {
    const w = manualWrite()
    const saves = throttledSaves(w.write)
    void saves.save('a')
    w.ok(0)
    void saves.save('b')
    await flush()
    expect(w.sent).toEqual(['a'])
    saves.flush()
    expect(w.sent).toEqual(['a', 'b'])
    w.ok(1)
    await flush()
    void saves.save('c')
    await flush()
    expect(w.sent).toEqual(['a', 'b'])
    await vi.advanceTimersByTimeAsync(SAVE_EVERY_MS)
    expect(w.sent).toEqual(['a', 'b', 'c'])
  })

  it('flush() while a write is in flight sends the waiting one as soon as it is answered', async () => {
    const w = manualWrite()
    const saves = throttledSaves(w.write)
    void saves.save('a')
    void saves.save('b')
    saves.flush()
    expect(w.sent).toEqual(['a'])
    w.ok(0)
    await flush()
    expect(w.sent).toEqual(['a', 'b'])
  })

  it('flush() with nothing waiting changes nothing', async () => {
    const w = manualWrite()
    const saves = throttledSaves(w.write)
    saves.flush()
    void saves.save('a')
    w.ok(0)
    void saves.save('b')
    await flush()
    expect(w.sent).toEqual(['a'])
  })

  it('a write that throws instead of rejecting still answers its callers and frees the queue', async () => {
    let calls = 0
    const saves = throttledSaves(() => {
      calls += 1
      if (calls === 1) throw new Error('boom')
      return Promise.resolve()
    })
    await expect(saves.save('a')).rejects.toThrow('boom')
    const next = saves.save('b')
    await vi.advanceTimersByTimeAsync(SAVE_EVERY_MS)
    await expect(next).resolves.toBeUndefined()
    expect(calls).toBe(2)
  })
})
