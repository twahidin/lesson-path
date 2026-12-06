import { useEffect, useId, useRef, useState } from 'react'
import { api, failureMessage } from '../../lib/api'
import type { RunNotesDetail } from '../handout/types'
import '../../styles/console.css'

const POLL_MS = 5000

/** How the class is doing on each blank of the handout, refreshed every 5 seconds while it is
 *  open. The teacher sees the accepted answers; students never do before the release. */
export default function NotesDetail({ rid, onClose }: { rid: number; onClose(): void }) {
  const [detail, setDetail] = useState<RunNotesDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const headingId = useId()
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => closeRef.current?.focus(), [])

  useEffect(() => {
    let alive = true
    const ctrl = new AbortController()
    const load = () => {
      api.teacher.runs.handout(rid, { signal: ctrl.signal }).then(
        (d) => { if (alive) { setDetail(d); setError(null) } },
        (e) => { if (alive) setError(failureMessage(e)) },
      )
    }
    load()
    const timer = setInterval(load, POLL_MS)
    return () => { alive = false; ctrl.abort(); clearInterval(timer) }
  }, [rid])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="scrim">
      <div role="dialog" aria-modal="true" aria-labelledby={headingId} className="dialog notes-detail">
        <h2 id={headingId} className="card-title">Notes by blank</h2>
        {error && <p role="alert" className="error">{error}</p>}
        {!detail && !error && <p className="muted">Loading…</p>}
        {detail && (
          <ul className="notes-list">
            {detail.blanks.map((b) => (
              <li key={b.id}>
                <span className="notes-line">
                  {`Blank ${b.number} · ${b.right_pct}% right`}
                  {b.top_wrong && ` · most common wrong: "${b.top_wrong.value}" (${b.top_wrong.names.join(', ')})`}
                </span>
                <span className="notes-sub muted">
                  {b.section ? `${b.section} · ` : ''}accepted: {b.answers.join(', ') || 'none'} · {b.filled} filled
                </span>
              </li>
            ))}
          </ul>
        )}
        <div className="row">
          <button type="button" ref={closeRef} className="btn" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  )
}
