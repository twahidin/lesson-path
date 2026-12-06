import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError } from '../../lib/api'
import { clearDraft, dropDrafts, nextSeq, readDraft, writeDraft } from '../../lib/drafts'
import type { RunSnapshot } from '../../lib/types'
import type { StudentHandoutData } from './types'

export type SaveStatus = 'saved' | 'saving' | 'offline'

export interface HandoutState {
  /** The handout, or null while it loads and when the run has none. */
  data: StudentHandoutData | null
  /** What each blank shows, by blank id: an unsaved draft wins over the saved answer. */
  values: Record<number, string>
  setValue(blankId: number, value: string): void
  status: SaveStatus
  /** No more typing: from the moment the poll sees the release (before the released handout has
   *  landed), or once a save is refused because the grace is over. The views make the blanks
   *  read-only. */
  locked: boolean
}

/** Changes are gathered this long before a save, and no two saves start closer than this. */
const THROTTLE_MS = 1000
/** After a failed save: 2, 4 and 8 s, then every 15 s. */
const RETRY_MS = [2000, 4000, 8000]
const RETRY_LAST_MS = 15000
/** The server takes at most this many blanks in one save. */
const MAX_ITEMS = 100

const retryDelay = (failures: number) => RETRY_MS[failures - 1] ?? RETRY_LAST_MS

/** The first `n` entries of `from`. */
function take(from: Map<number, string>, n: number): Map<number, string> {
  return new Map([...from].slice(0, n))
}

interface QueueEvents {
  status(status: SaveStatus): void
  /** A 409: the grace after the end or the release is over. The queue has stopped and the drafts
   *  are gone; the handout should be fetched again. */
  closed(): void
  /** A 422 refused a batch. The queue waits for `reconcile` with the handout fetched again. */
  refused(): void
}

/** The saves of one run's handout, timed by `setTimeout` alone. One throttled save is in flight at
 *  a time; a page going away sends at once with `keepalive`, past that rule. Every item carries a
 *  fresh `nextSeq()`, so of two saves from this tab the server keeps the later one, whichever
 *  arrives last. A draft is cleared only when a save of that same value is answered `saved`. */
class SaveQueue {
  /** Changed and not yet sent: blank id to its latest value. */
  private pending = new Map<number, string>()
  /** What the throttled save in flight carries. */
  private sending = new Map<number, string>()
  /** The latest value typed for each blank: a failed save puts back only a value still current. */
  private latest = new Map<number, string>()
  private inFlight = false
  /** keepalive saves in flight. */
  private extra = 0
  /** The wait after the first change, so a burst of typing goes in one save. */
  private timer: ReturnType<typeof setTimeout> | undefined
  /** Open for THROTTLE_MS after a save starts; nothing else is sent until it closes. */
  private window: ReturnType<typeof setTimeout> | undefined
  private retry: ReturnType<typeof setTimeout> | undefined
  private failures = 0
  private ended = false
  /** After a 422, nothing is sent until the handout is fetched again. */
  private paused = false
  private refused: Map<number, string> | null = null
  /** The batch in flight is a refused one sent again: refused twice, it is dropped. */
  private retrying = false
  /** `finish` has run: what never saved has had its one last try. */
  private finished = false
  private waiters: (() => void)[] = []

  constructor(private readonly runId: number, private readonly on: QueueEvents) {}

  get stopped(): boolean { return this.ended }

  /** The value this queue still has to send for a blank, if any. */
  unsent(blankId: number): string | undefined {
    return this.pending.get(blankId) ?? this.sending.get(blankId)
  }

  add(blankId: number, value: string): void {
    if (this.ended) return
    this.pending.set(blankId, value)
    this.latest.set(blankId, value)
    if (!this.timer && !this.inFlight && !this.window && !this.retry && !this.paused) {
      this.timer = setTimeout(() => { this.timer = undefined; this.pump() }, THROTTLE_MS)
    }
    this.report()
  }

  /** pagehide, or the page hidden: send what waits, and what is in flight, now and with
   *  `keepalive`. A page being unloaded abandons an ordinary request; a keepalive one outlives it.
   *  `alsoInFlight` is false on unmount, which abandons nothing. */
  flush(alsoInFlight = true): void {
    if (this.ended || this.paused) return
    const all = new Map(alsoInFlight ? [...this.sending, ...this.pending] : this.pending)
    if (!all.size) return
    clearTimeout(this.timer)
    this.timer = undefined
    const batch = take(all, MAX_ITEMS)
    for (const id of batch.keys()) this.pending.delete(id)
    void this.post(batch, true).then(() => this.pump())
  }

  /** Sends what waits now and resolves once it is answered (or failed), so a fetch that follows
   *  sees it saved. Used before fetching the handout again, as when the answers are released. It
   *  goes past the throttle and past a retry that is waiting (the network may be back, and the
   *  grace after a release is short), but makes one attempt: if that fails, the fetch goes ahead. */
  async drain(): Promise<void> {
    for (let round = 0; round < 3; round += 1) {
      if (this.ended || this.paused || (!this.inFlight && !this.pending.size)) return
      if (!this.inFlight) {
        for (const t of [this.timer, this.window, this.retry]) clearTimeout(t)
        this.timer = this.window = this.retry = undefined
        void this.sendNext()
      }
      await new Promise<void>((resolve) => this.waiters.push(resolve))
      if (this.retry) return // that attempt failed
    }
  }

  /** The answers are released: the queue stops, and what never saved (`unsent`: queued values and
   *  drafts that differ from the saved answers) is sent once, since the server still takes it for
   *  10 s. Resolves true when the server took any of it, so the results are fetched again to mark
   *  it. A 409 (the grace is over) drops the drafts; any other failure keeps them, so a reload
   *  inside the grace tries once more. Only the first call sends. */
  async finish(unsent: Map<number, string>): Promise<boolean> {
    const first = !this.finished
    this.finished = true
    this.stop()
    if (!first || !unsent.size) return false
    const batch = take(unsent, MAX_ITEMS)
    const items = [...batch].map(([blank_id, value]) => ({ blank_id, value, seq: nextSeq() }))
    try {
      const res = await api.student.saveAnswers(items)
      for (const id of res.saved) {
        const value = batch.get(id)
        if (value !== undefined) clearDraft(this.runId, id, value)
      }
      return res.saved.length > 0
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) dropDrafts(this.runId)
      return false
    }
  }

  /** The handout as fetched again: forget blanks it no longer has. After a refusal, send the rest
   *  again; when dropping removed no blank of the refused batch, the batch could only be refused
   *  again, so it is dropped instead. */
  reconcile(ids: Set<number>): void {
    // deleting while iterating a Map is safe: the iteration skips what was deleted
    for (const id of this.pending.keys()) if (!ids.has(id)) this.pending.delete(id)
    const refused = this.refused
    this.refused = null
    if (refused) {
      if ([...refused.keys()].some((id) => !ids.has(id))) this.retrying = true
      else for (const [id, value] of refused) if (this.pending.get(id) === value) this.pending.delete(id)
    }
    this.paused = false
    this.pump()
    this.report()
  }

  /** No more saves: the answers are released, the grace is over, or the student signed out. */
  stop(): void {
    this.ended = true
    this.pending.clear()
    this.failures = 0
    for (const t of [this.timer, this.window, this.retry]) clearTimeout(t)
    this.timer = this.window = this.retry = undefined
    this.waiters.splice(0).forEach((w) => w())
    this.report()
  }

  /** Unmounting (the run ended under the student): what waits goes now, so it lands in the grace. */
  dispose(): void {
    this.flush(false)
    this.stop()
  }

  /** Sends what waits when nothing holds it back. */
  private pump(): void {
    if (this.ended || this.paused || this.inFlight || this.window || this.retry || this.timer) return
    if (this.pending.size) void this.sendNext()
  }

  private async sendNext(): Promise<void> {
    const batch = take(this.pending, MAX_ITEMS)
    for (const id of batch.keys()) this.pending.delete(id)
    this.sending = batch
    this.inFlight = true
    this.window = setTimeout(() => { this.window = undefined; this.pump() }, THROTTLE_MS)
    this.report()
    await this.post(batch, false)
    this.inFlight = false
    this.sending = new Map()
    this.waiters.splice(0).forEach((w) => w())
    this.pump()
    this.report()
  }

  private async post(batch: Map<number, string>, keepalive: boolean): Promise<void> {
    const items = [...batch].map(([blank_id, value]) => ({ blank_id, value, seq: nextSeq() }))
    if (keepalive) this.extra += 1
    this.report()
    try {
      const res = await api.student.saveAnswers(items, keepalive ? { keepalive: true } : undefined)
      this.failures = 0
      this.retrying = false
      clearTimeout(this.retry)
      this.retry = undefined
      for (const id of res.saved) {
        const value = batch.get(id)
        if (value !== undefined) clearDraft(this.runId, id, value)
      }
      // An ignored blank: this tab already saved a later value. Its draft stays until that one is
      // answered `saved`, and it is not sent again.
    } catch (e) {
      this.failed(e, batch)
    } finally {
      if (keepalive) this.extra -= 1
    }
    this.report()
  }

  private failed(e: unknown, batch: Map<number, string>): void {
    if (this.ended) return
    const status = e instanceof ApiError ? e.status : 0
    if (status === 409) {
      this.stop()
      dropDrafts(this.runId)
      this.on.closed()
      return
    }
    if (status === 401) { this.stop(); return } // lib/api.ts has signed the student out
    if (status === 422) {
      if (this.retrying) { this.retrying = false; return } // refused again: dropped
      this.putBack(batch)
      this.refused = batch
      this.paused = true
      this.on.refused()
      return
    }
    // The network, a timeout or a 5xx: try again later.
    this.putBack(batch)
    this.failures += 1
    clearTimeout(this.retry)
    this.retry = setTimeout(() => { this.retry = undefined; this.pump() }, retryDelay(this.failures))
  }

  /** Back in the queue, unless the student has typed on since (that newer value is sent instead). */
  private putBack(batch: Map<number, string>): void {
    for (const [id, value] of batch) {
      if (!this.pending.has(id) && this.latest.get(id) === value) this.pending.set(id, value)
    }
  }

  private report(): void {
    let status: SaveStatus = 'saved'
    if (!this.ended && this.failures > 0) status = 'offline'
    else if (!this.ended && (this.pending.size || this.inFlight || this.extra)) status = 'saving'
    this.on.status(status)
  }
}

/** The student's handout for the live run: loads it (again whenever its version or the release
 *  moves), keeps a draft of every change in sessionStorage, and saves as the student types. */
export function useHandout(run: RunSnapshot | null): HandoutState {
  const runId = run?.id ?? null
  const version = run?.handout?.version ?? null
  const released = run?.answers_released ?? false

  const [data, setData] = useState<StudentHandoutData | null>(null)
  const [values, setValues] = useState<Record<number, string>>({})
  const [status, setStatus] = useState<SaveStatus>('saved')
  // A save was refused with a 409: the grace after the end or the release is over.
  const [closed, setClosed] = useState(false)
  // Bumped to fetch the handout again after a 409, a 422, or a last save after the release.
  const [reload, setReload] = useState(0)
  const queueRef = useRef<SaveQueue | null>(null)
  const dataRef = useRef<StudentHandoutData | null>(null)
  // What the student typed after the handout fetch in progress went out. Its answer can be older
  // than a save that has landed (and cleared its draft) since, so these blanks keep what was typed.
  const typedSince = useRef(new Map<number, string>())

  useEffect(() => {
    if (runId === null) return
    const queue = new SaveQueue(runId, {
      status: setStatus,
      closed: () => {
        setClosed(true)
        setReload((n) => n + 1)
      },
      refused: () => setReload((n) => n + 1),
    })
    queueRef.current = queue
    const onPageHide = () => queue.flush()
    const onVisibility = () => { if (document.visibilityState === 'hidden') queue.flush() }
    window.addEventListener('pagehide', onPageHide)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      window.removeEventListener('pagehide', onPageHide)
      document.removeEventListener('visibilitychange', onVisibility)
      queue.dispose()
      if (queueRef.current === queue) queueRef.current = null
    }
  }, [runId])

  useEffect(() => {
    if (runId === null || version === null) return
    let cancelled = false
    let attempts = 0
    let timer: ReturnType<typeof setTimeout> | undefined

    function apply(h: StudentHandoutData, rid: number) {
      const queue = queueRef.current
      const ids = new Set(h.blanks.map((b) => b.id))
      dropDrafts(rid, (id) => !ids.has(id))
      const next: Record<number, string> = {}
      const unsent = new Map<number, string>()
      for (const b of h.blanks) {
        const saved = h.answers[String(b.id)] ?? ''
        const typed = typedSince.current.get(b.id)
        if (!h.released && typed !== undefined) {
          next[b.id] = typed // already queued, in flight or saved
          continue
        }
        const mine = queue?.unsent(b.id) ?? readDraft(rid, b.id)
        if (mine === null || mine === saved) {
          if (mine !== null) clearDraft(rid, b.id, mine)
          next[b.id] = saved
        } else if (h.released) {
          // The saved answers are what the results were marked against, so they are shown; what
          // never saved gets one last try below.
          next[b.id] = saved
          unsent.set(b.id, mine)
        } else {
          next[b.id] = mine
          queue?.add(b.id, mine)
        }
      }
      if (h.released) {
        void queue?.finish(unsent).then((took) => { if (took) setReload((n) => n + 1) })
      } else {
        queue?.reconcile(ids)
      }
      dataRef.current = h
      setData(h)
      setValues(next)
    }

    async function load(rid: number) {
      // Send what waits first: after a release, the results must be marked against it.
      await queueRef.current?.drain()
      if (cancelled) return
      typedSince.current = new Map()
      try {
        const h = await api.student.handout()
        if (!cancelled) apply(h, rid)
      } catch (e) {
        if (cancelled) return
        // 409 (no live lesson: the poll will say so) and 404 (no handout) are not worth asking
        // again; the network or a 5xx is.
        if (e instanceof ApiError && e.status < 500) return
        attempts += 1
        timer = setTimeout(() => void load(rid), retryDelay(attempts))
      }
    }

    void load(runId)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [runId, version, released, reload])

  // Read-only from the moment the poll sees the release, not when the released handout lands: a
  // change typed in between could be saved after that fetch and never shown.
  const locked = released || closed || (data?.released ?? false)
  const setValue = useCallback((blankId: number, value: string) => {
    const h = dataRef.current
    const queue = queueRef.current
    if (runId === null || released || !h || h.released || !queue || queue.stopped) return
    if (!h.blanks.some((b) => b.id === blankId)) return
    setValues((v) => ({ ...v, [blankId]: value }))
    typedSince.current.set(blankId, value)
    writeDraft(runId, blankId, value)
    queue.add(blankId, value)
  }, [runId, released])

  const live = runId !== null && version !== null
  return useMemo(() => ({
    data: live ? data : null,
    values: live ? values : {},
    setValue,
    status,
    locked,
  }), [live, data, values, setValue, status, locked])
}
