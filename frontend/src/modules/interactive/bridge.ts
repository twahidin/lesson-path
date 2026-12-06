/** The student page's half of the lesson runtime (`backend/app/services/lesson_runtime.py` is the
 *  page's half). A page in a sandboxed frame calls `lesson.progress`, `score`, `event`,
 *  `complete`, `save` and `load`, which post `{tlp: 1, id?, call, ...}` to this window with `'*'`
 *  (the frame's origin is opaque, and nothing either way is secret). The bridge takes a message
 *  only from the one frame's window, checks every field again (the page is untrusted, and one bad
 *  field would make the server refuse a whole report), and answers each `save` and `load` with
 *  `{tlp: 1, id, ok, value | error}` posted to the frame's window. The runtime has no reply
 *  timeout, so every `save` and `load` taken is answered, a refused one included. */

/** What answers a frame's calls. Which ones (live, review, preview) is the caller's choice. */
export interface LessonHandlers {
  progress(v: number): void
  score(points: number, max: number): void
  event(name: string, data: unknown): void
  complete(): void
  save(state: unknown): Promise<void>
  load(): Promise<unknown>
  /** An event refused here (a bad name, or data that is not JSON of at most 2 KB): counted into
   *  the report's `dropped`, never sent. */
  dropped?(): void
}

/** The limits the runtime enforces before it posts, and the server again (Global Constraints,
 *  "Interactive limits"). */
export const MAX_EVENT_NAME = 64
export const MAX_EVENT_BYTES = 2048
export const MAX_STATE_BYTES = 65536
/** The runtime's ids are a short nonce and a counter; a longer one did not come from it. */
const MAX_ID = 128

export const SAVE_REFUSED = 'save takes JSON up to 64 KB'
const REFUSED = 'The lesson refused that'

type Reply =
  | { tlp: 1; id: string; ok: true; value: unknown }
  | { tlp: 1; id: string; ok: false; error: string }

const encoder = new TextEncoder()

/** True when `text` is at most `max` bytes of UTF-8. A UTF-16 unit is never less than one byte
 *  nor more than three, which settles most texts without encoding them. */
function fits(text: string, max: number): boolean {
  if (text.length > max) return false
  if (text.length * 3 <= max) return true
  return encoder.encode(text).length <= max
}

/** `value` as JSON text of at most `max` bytes, or undefined (not JSON, a cycle, a BigInt, or too
 *  big). */
function jsonWithin(value: unknown, max: number): string | undefined {
  let text: string | undefined
  try {
    text = JSON.stringify(value)
  } catch {
    return undefined
  }
  return typeof text === 'string' && fits(text, max) ? text : undefined
}

const isNumber = (n: unknown): n is number => typeof n === 'number' && Number.isFinite(n)

function messageOf(e: unknown): string {
  const m = e instanceof Error ? e.message : undefined
  return typeof m === 'string' && m !== '' ? m : REFUSED
}

/** The handler's promise, or a rejected one when it throws instead of rejecting. */
function attempt(fn: () => Promise<unknown>): Promise<unknown> {
  try {
    return Promise.resolve(fn())
  } catch (e) {
    return Promise.reject(e)
  }
}

/** Answers `frame`'s runtime calls with `h` until the returned detach is called. One `message`
 *  listener on `window`; a message from any other source, without `tlp: 1` or without a known
 *  `call` is ignored. Detaching stops taking messages; a `save` or `load` already taken is still
 *  answered, to the frame's window as it is when the answer comes (none if the frame has gone):
 *  the frame re-attaches on each `load` event, and a call the page made while loading must not
 *  hang. An answer can never reach a later document's call: the runtime's ids carry a nonce of
 *  their own document. */
export function attachLessonBridge(frame: HTMLIFrameElement, h: LessonHandlers): () => void {
  let listening = true

  const reply = (msg: Reply) => {
    try {
      frame.contentWindow?.postMessage(msg, '*')
    } catch {
      // the frame is going away: there is no one to answer
    }
  }

  const answer = (id: string, result: Promise<unknown>) => {
    result.then(
      (value) => reply({ tlp: 1, id, ok: true, value: value === undefined ? null : value }),
      (e: unknown) => reply({ tlp: 1, id, ok: false, error: messageOf(e) }),
    )
  }

  const take = (m: Record<string, unknown>) => {
    if (m.tlp !== 1) return
    switch (m.call) {
      case 'progress':
        if (isNumber(m.value)) h.progress(Math.min(1, Math.max(0, m.value)))
        return
      case 'score': {
        const { points, max } = m
        if (isNumber(points) && isNumber(max) && max > 0 && points >= 0 && points <= max) h.score(points, max)
        return
      }
      case 'event': {
        const { name } = m
        const json = jsonWithin(m.data === undefined ? null : m.data, MAX_EVENT_BYTES)
        if (typeof name === 'string' && name.length >= 1 && name.length <= MAX_EVENT_NAME && json !== undefined) {
          h.event(name, JSON.parse(json))
        } else {
          h.dropped?.()
        }
        return
      }
      case 'complete':
        h.complete()
        return
      case 'save': {
        if (typeof m.id !== 'string' || m.id.length > MAX_ID) return
        const json = jsonWithin(m.state, MAX_STATE_BYTES)
        answer(m.id, json === undefined
          ? Promise.reject(new Error(SAVE_REFUSED))
          : attempt(() => h.save(JSON.parse(json)).then(() => null)))
        return
      }
      case 'load':
        if (typeof m.id !== 'string' || m.id.length > MAX_ID) return
        answer(m.id, attempt(() => h.load()))
        return
      default:
    }
  }

  const onMessage = (event: MessageEvent) => {
    if (!listening) return
    const win = frame.contentWindow
    if (win === null || event.source !== win) return
    const data: unknown = event.data
    if (typeof data !== 'object' || data === null || Array.isArray(data)) return
    try {
      take(data as Record<string, unknown>)
    } catch {
      // A handler's fault, or a hostile value: one message never stops the bridge.
    }
  }

  window.addEventListener('message', onMessage)
  return () => {
    listening = false
    window.removeEventListener('message', onMessage)
  }
}
