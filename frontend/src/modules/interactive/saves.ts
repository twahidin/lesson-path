/** At least this long between the starts of two saves from one frame: a page that saves on every
 *  keystroke costs one write a second per student, not one per round trip. */
export const SAVE_EVERY_MS = 1000

interface Waiter { resolve(): void; reject(e: unknown): void }

/** One write's worth of saves: the latest value, everyone waiting on it, and a promise that
 *  resolves once that write has been answered, either way. */
interface Batch<T> {
  value: T
  waiters: Waiter[]
  settled: Promise<void>
  settle(): void
}

function batchOf<T>(value: T): Batch<T> {
  let settle!: () => void
  const settled = new Promise<void>((resolve) => { settle = resolve })
  return { value, waiters: [], settled, settle }
}

export interface ThrottledSaves<T> {
  /** Resolves (or rejects) with the outcome of the write that carried `value` or a later one. */
  save(value: T): Promise<void>
  /** Resolves once every save made so far has been sent and answered (succeeded or not), so a
   *  read that follows sees them. Never rejects. */
  settled(): Promise<void>
  /** Send a waiting save now rather than at its turn (the frame is going away, or the step is
   *  no longer live): at once, or as soon as the write in flight is answered. */
  flush(): void
}

/** Saves from one frame: one write in flight at a time, and at most one started every
 *  `everyMs`. A save that comes while a write is in flight, or sooner than that after the last
 *  one started, waits its turn, and a later one replaces its value, so every save made in between
 *  goes as one write carrying the latest state. Every caller is answered. Only `setTimeout`
 *  keeps time. */
export function throttledSaves<T>(
  write: (value: T) => Promise<void>,
  everyMs = SAVE_EVERY_MS,
): ThrottledSaves<T> {
  let inFlight: Batch<T> | null = null
  let waiting: Batch<T> | null = null
  // A write started less than `everyMs` ago; `cooldown` ends it.
  let cooling = false
  let cooldown: ReturnType<typeof setTimeout> | undefined
  // `flush` asked for the waiting save to skip the rest of the cool-down (once).
  let hurry = false

  const next = () => {
    if (!waiting || inFlight || (cooling && !hurry)) return
    const batch = waiting
    waiting = null
    hurry = false
    start(batch)
  }

  const start = (batch: Batch<T>) => {
    inFlight = batch
    cooling = true
    clearTimeout(cooldown) // a flushed write starts a full second of its own
    cooldown = setTimeout(() => {
      cooldown = undefined
      cooling = false
      next()
    }, everyMs)
    let done: Promise<void>
    try {
      done = write(batch.value)
    } catch (e) {
      done = Promise.reject(e)
    }
    done.then(
      () => batch.waiters.forEach((w) => w.resolve()),
      (e: unknown) => batch.waiters.forEach((w) => w.reject(e)),
    ).finally(() => {
      inFlight = null
      batch.settle()
      next()
    })
  }

  return {
    save: (value) => new Promise<void>((resolve, reject) => {
      if (waiting) waiting.value = value
      else waiting = batchOf(value)
      waiting.waiters.push({ resolve, reject })
      next()
    }),
    settled: () => (waiting ?? inFlight)?.settled ?? Promise.resolve(),
    flush: () => {
      if (!waiting) return
      hurry = true
      next()
    },
  }
}
