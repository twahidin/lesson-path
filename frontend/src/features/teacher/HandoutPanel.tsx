import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../lib/api'
import type { HandoutSummary } from '../handout/types'
import { handoutError, plural } from '../handout/messages'

interface Props {
  lessonId: number
  handout: HandoutSummary | null
  /** The new counts after an upload, or null once the handout is removed. */
  onChange(handout: HandoutSummary | null): void
}

/** The lesson's Word handout: upload, a summary of what was found, and the way to review it. */
export default function HandoutPanel({ lessonId, handout, onChange }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)
  // A re-selected file is a new change event only if the input was cleared first.
  const [inputKey, setInputKey] = useState(0)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => { alive.current = false }
  }, [])

  async function upload(file: File) {
    setBusy(true)
    setError(null)
    try {
      const view = await api.teacher.lessons.uploadHandout(lessonId, file)
      if (!alive.current) return
      onChange({ version: view.version, sections: view.sections.length, blanks: view.blanks.length })
    } catch (e) {
      if (alive.current) setError(handoutError(e, "Couldn't upload the file. Try again."))
    }
    if (alive.current) setBusy(false)
  }

  async function remove() {
    setBusy(true)
    setError(null)
    try {
      await api.teacher.lessons.removeHandout(lessonId)
      if (!alive.current) return
      setConfirming(false)
      onChange(null)
    } catch (e) {
      if (alive.current) setError(handoutError(e, "Couldn't remove the handout. Try again."))
    }
    if (alive.current) setBusy(false)
  }

  return (
    <section className="card" aria-labelledby="handout-h">
      <h2 id="handout-h" className="card-title">Handout</h2>
      <div className="row">
        <label className="btn">
          Upload Word handout
          <input
            key={inputKey}
            className="visually-hidden"
            type="file"
            accept=".docx"
            disabled={busy}
            onChange={(e) => {
              const file = e.target.files?.[0]
              setInputKey((k) => k + 1)
              if (file) void upload(file)
            }}
          />
        </label>
        {handout && !confirming && (
          <button type="button" className="btn" disabled={busy} onClick={() => setConfirming(true)}>
            Remove handout
          </button>
        )}
        {handout && confirming && (
          <>
            <button type="button" className="btn" disabled={busy} onClick={() => void remove()}>
              Yes, remove it
            </button>
            <button type="button" className="btn" disabled={busy} onClick={() => setConfirming(false)}>
              Keep it
            </button>
          </>
        )}
        <p className="muted basis-full">Highlight a word in Word to make it a blank for students to fill in.</p>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      {busy && !error && <p role="status">Working…</p>}
      {handout
        ? (
          <p>
            <span>{`${plural(handout.blanks, 'blank', 'blanks')} in ${plural(handout.sections, 'section', 'sections')}`}</span>
            {' '}
            <Link to={`/teacher/lessons/${lessonId}/handout`}>Review the handout</Link>
          </p>
        )
        : <p className="muted">No handout yet.</p>}
    </section>
  )
}
