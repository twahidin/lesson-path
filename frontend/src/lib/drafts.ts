// What a student has typed into the handout and not yet seen saved, and the two values that
// order this tab's saves. sessionStorage, never localStorage: a reload keeps them, closing the tab
// (on a shared classroom device) drops them.

const CLIENT = 'tlp.client'
const SEQ = 'tlp.seq'
/** The server's rule for a client id. */
const CLIENT_PATTERN = /^[A-Za-z0-9_-]{8,64}$/

const draftKey = (runId: number, blankId: number) => `tlp.draft.${runId}.${blankId}`

// Storage can refuse a write (full, or blocked by the browser); a draft is a safety net, so a
// failure to keep one must never stop the student typing.
function get(key: string): string | null {
  try { return sessionStorage.getItem(key) } catch { return null }
}
function set(key: string, value: string): void {
  try { sessionStorage.setItem(key, value) } catch { /* see above */ }
}
function remove(key: string): void {
  try { sessionStorage.removeItem(key) } catch { /* see above */ }
}

export function readDraft(runId: number, blankId: number): string | null {
  return get(draftKey(runId, blankId))
}

export function writeDraft(runId: number, blankId: number, value: string): void {
  set(draftKey(runId, blankId), value)
}

/** Clears the draft only while it still holds `value`: a save answered after the student typed
 *  on must not take the newer text with it. */
export function clearDraft(runId: number, blankId: number, value: string): void {
  if (readDraft(runId, blankId) === value) remove(draftKey(runId, blankId))
}

/** Removes every key that starts with `prefix` and whose rest `which` picks. */
function removeAll(prefix: string, which: (rest: string) => boolean = () => true): void {
  try {
    const keys: string[] = []
    for (let i = 0; i < sessionStorage.length; i += 1) {
      const key = sessionStorage.key(i)
      if (key?.startsWith(prefix) && which(key.slice(prefix.length))) keys.push(key)
    }
    keys.forEach(remove)
  } catch { /* see above */ }
}

/** Clears the run's drafts outright, every one or those `which` picks. */
export function dropDrafts(runId: number, which: (blankId: number) => boolean = () => true): void {
  removeAll(`tlp.draft.${runId}.`, (rest) => which(Number(rest)))
}

/** Clears every draft in the tab, whatever the run. A student signing in or out takes them away,
 *  so the next person on a shared device never sees, or saves as theirs, what someone else typed.
 *  The tab's client id and seq stay: they order this tab's saves, whoever is signed in. */
export function clearDrafts(): void {
  removeAll('tlp.draft.')
}

/** This tab's id, made once and kept as `tlp.client`: the server orders one tab's saves by `seq`,
 *  and lets the last to arrive win between tabs. Hex from `getRandomValues`, since
 *  `crypto.randomUUID` is missing on a plain-http origin. */
export function clientId(): string {
  const kept = get(CLIENT)
  if (kept && CLIENT_PATTERN.test(kept)) return kept
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  const id = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
  set(CLIENT, id)
  return id
}

/** The next save's order number: the clock, but always above the last one this tab used, even
 *  across a reload and even when the clock stands still or steps back. A save delayed by a reload
 *  then arrives with a lower number than the one sent after it, and the server ignores it. */
export function nextSeq(): number {
  const last = Number(get(SEQ))
  const seq = Math.max(Date.now(), Number.isSafeInteger(last) ? last + 1 : 0)
  set(SEQ, String(seq))
  return seq
}
