import { api, ApiError } from '../../lib/api'
import type { StepReport } from '../../lib/types'

/** Sends one report for a step (`api.student.report`). */
export type SendReport = (stepId: number, report: StepReport, init?: RequestInit) => Promise<void>

/** What a live interactive page reports, already checked by the bridge. */
export interface Reporter {
  progress(v: number): void
  score(points: number, max: number): void
  event(name: string, data: unknown): void
  complete(): void
  /** An event refused before it reached here: counted into `dropped`. */
  dropped(): void
}

/** A report goes at most once a second; the first call waits that long, so a burst is one. */
export const THROTTLE_MS = 1000
/** Events held at most; any more are dropped and counted. */
export const MAX_HELD_EVENTS = 100
/** Events in one report (the server refuses more). */
export const MAX_EVENTS = 50
/** Seconds on screen in one report (the server refuses more); the rest is carried. */
export const MAX_SECONDS = 120
/** A dropped count in one report (the server refuses more); the rest is carried. */
export const MAX_DROPPED = 1_000_000
/** Time on screen is sent at least this often, even when the page makes no calls. */
export const SECONDS_EVERY = 30
/** The bytes of event data a keepalive report may carry: the browser refuses keepalive bodies
 *  past 64 KB in all, and the handout's own last save may be going out beside this one. */
const KEEPALIVE_EVENT_BYTES = 16 * 1024
/** The longest stretch one count of time on screen may add: past it, the device was asleep. */
const MAX_GAP_MS = 5000

const encoder = new TextEncoder()

const retryDelay = (failures: number) => Math.min(30_000, 1000 * 2 ** (failures - 1))

interface Held {
  progress: number | null
  score: { points: number; max: number } | null
  completed: boolean
  events: { name: string; data: unknown }[]
  dropped: number
  seconds: number
}

const visible = () => document.visibilityState === 'visible'

/** Holds what a live interactive page reports for step `stepId` and sends it with `send`: the last
 *  progress and score, `completed`, up to 100 events (any more are dropped and counted), and the
 *  whole seconds the frame was on screen while the page was visible. One report is in flight at
 *  a time, at most once a second; the first `complete()` goes at once; time alone goes every
 *  30 s. A page being hidden or going away (`pagehide`), and `dispose`, send what is held with
 *  `keepalive`; what does not fit the last report is counted into its `dropped`.
 *
 *  A failed send (the network, a timeout, a 5xx) keeps what it held for the next one; a 409 (the
 *  step closed) drops it; any other 4xx drops it with a console warning, since sending it again
 *  would only be refused again. */
export function createReporter(
  stepId: number, send: SendReport = api.student.report,
): Reporter & { flush(keepalive?: boolean): void; dispose(): void } {
  const held: Held = { progress: null, score: null, completed: false, events: [], dropped: 0, seconds: 0 }
  let inFlight = false
  /** Sending was asked for while a report was in flight: it goes as soon as that is answered. */
  let urgent = false
  let disposed = false
  /** `complete()` has gone at once already: a later one is throttled like any other call, so a
   *  page that calls it in a loop cannot send a report per round trip. */
  let completeSent = false
  let failures = 0
  /** The wait after the first call, so a burst goes in one report. */
  let timer: ReturnType<typeof setTimeout> | undefined
  /** Open for THROTTLE_MS after a report starts; nothing else goes until it closes. */
  let cooldown: ReturnType<typeof setTimeout> | undefined
  let retry: ReturnType<typeof setTimeout> | undefined
  let tick: ReturnType<typeof setTimeout> | undefined
  /** Time on screen: counted from here while visible (null while hidden), `ms` not yet whole. */
  let since: number | null = visible() ? Date.now() : null
  let ms = 0

  const count = () => {
    if (since === null) return
    const now = Date.now()
    ms += Math.min(Math.max(0, now - since), MAX_GAP_MS)
    since = now
    held.seconds += Math.floor(ms / 1000)
    ms %= 1000
  }

  const startTicking = () => {
    clearTimeout(tick)
    tick = setTimeout(function next() {
      count()
      if (held.seconds >= SECONDS_EVERY) pump()
      tick = setTimeout(next, 1000)
    }, 1000)
  }

  const something = () =>
    held.progress !== null || held.score !== null || held.completed ||
    held.events.length > 0 || held.dropped > 0

  const anything = () => something() || held.seconds > 0

  /** Takes one report's worth from what is held. */
  const take = (eventBytes: number): StepReport => {
    const report: StepReport = {}
    if (held.progress !== null) report.progress = held.progress
    if (held.score !== null) report.score = held.score
    if (held.completed) report.completed = true
    let n = Math.min(held.events.length, MAX_EVENTS)
    if (eventBytes !== Infinity) {
      // At least one: an event the bridge passed is never more than about 2 KB.
      let bytes = 0
      for (let i = 0; i < n; i += 1) {
        bytes += encoder.encode(JSON.stringify(held.events[i])).length
        if (i > 0 && bytes > eventBytes) { n = i; break }
      }
    }
    if (n) report.events = held.events.splice(0, n)
    const dropped = Math.min(held.dropped, MAX_DROPPED)
    if (dropped) report.dropped = dropped
    const seconds = Math.min(held.seconds, MAX_SECONDS)
    if (seconds) report.seconds = seconds
    held.progress = null
    held.score = null
    held.completed = false
    held.dropped -= dropped
    held.seconds -= seconds
    return report
  }

  /** Back in what is held after a failed send: a newer progress or score wins, the events go
   *  back in front (past 100, the newest are dropped and counted), and the counts add up. */
  const putBack = (r: StepReport) => {
    if (held.progress === null && r.progress !== undefined) held.progress = r.progress
    if (held.score === null && r.score !== undefined) held.score = r.score
    if (r.completed) held.completed = true
    const events = [...(r.events ?? []), ...held.events]
    held.events = events.slice(0, MAX_HELD_EVENTS)
    held.dropped += (r.dropped ?? 0) + (events.length - held.events.length)
    held.seconds += r.seconds ?? 0
  }

  /** What a refusal means: 'keep' to send it again later, else it is dropped. */
  const outcome = (e: unknown): 'keep' | 'drop' => {
    if (!(e instanceof ApiError) || e.status >= 500) return 'keep'
    if (e.status !== 409) console.warn(`lesson: a report for step ${stepId} was refused and dropped:`, e.message)
    return 'drop'
  }

  const failed = (r: StepReport, e: unknown) => {
    if (outcome(e) === 'drop' || disposed) return
    putBack(r)
    failures += 1
    clearTimeout(retry)
    retry = setTimeout(() => { retry = undefined; pump() }, retryDelay(failures))
  }

  async function sendNext(): Promise<void> {
    clearTimeout(timer)
    timer = undefined
    count()
    const report = take(Infinity)
    inFlight = true
    clearTimeout(cooldown)
    cooldown = setTimeout(() => { cooldown = undefined; pump() }, THROTTLE_MS)
    try {
      await send(stepId, report)
      failures = 0
    } catch (e) {
      failed(report, e)
    }
    inFlight = false
    if (urgent && !disposed && !retry && anything()) {
      urgent = false
      void sendNext()
      return
    }
    urgent = false
    pump()
  }

  /** Sends what is held when nothing holds it back: time alone waits for 30 s of it. */
  function pump(): void {
    if (disposed || inFlight || cooldown || retry || timer) return
    if (something() || held.seconds >= SECONDS_EVERY) void sendNext()
  }

  /** A call came in: the report goes after the throttle, unless something already holds it. */
  const note = () => {
    if (disposed || timer || inFlight || cooldown || retry) return
    timer = setTimeout(() => { timer = undefined; pump() }, THROTTLE_MS)
  }

  /** Sends what is held now, past the throttle. With `keepalive` (a page hidden or going away)
   *  it goes at once, beside any report in flight, and outlives the page; it never carries what
   *  is in flight (seconds and events add up on the server). Without, it goes as soon as the
   *  report in flight is answered. */
  function flush(keepalive = false, last = false): void {
    if (disposed) return
    count()
    if (!anything()) return
    if (!keepalive) {
      if (inFlight) { urgent = true; return }
      clearTimeout(cooldown)
      clearTimeout(retry)
      cooldown = retry = undefined
      void sendNext()
      return
    }
    const report = take(KEEPALIVE_EVENT_BYTES)
    if (last && held.events.length) {
      // Nothing goes after the last report: events that did not fit are counted, not lost.
      const dropped = (report.dropped ?? 0) + held.events.length
      report.dropped = Math.min(dropped, MAX_DROPPED)
      held.events = []
    }
    send(stepId, report, { keepalive: true }).catch((e: unknown) => failed(report, e))
    // What did not fit goes the ordinary way.
    if (anything()) note()
  }

  const onPageHide = () => flush(true)
  const onVisibility = () => {
    count()
    if (visible()) {
      since = Date.now()
      ms = 0
      startTicking()
    } else {
      since = null
      flush(true)
    }
  }
  window.addEventListener('pagehide', onPageHide)
  document.addEventListener('visibilitychange', onVisibility)
  startTicking()

  return {
    progress(v) {
      held.progress = v
      note()
    },
    score(points, max) {
      held.score = { points, max }
      note()
    },
    event(name, data) {
      if (held.events.length >= MAX_HELD_EVENTS) held.dropped += 1
      else held.events.push({ name, data })
      note()
    },
    complete() {
      held.completed = true
      if (completeSent) { note(); return }
      completeSent = true
      flush()
    },
    dropped() {
      held.dropped += 1
      note()
    },
    flush,
    dispose() {
      if (disposed) return
      flush(true, true)
      disposed = true
      for (const t of [timer, cooldown, retry, tick]) clearTimeout(t)
      window.removeEventListener('pagehide', onPageHide)
      document.removeEventListener('visibilitychange', onVisibility)
    },
  }
}
