import { useState } from 'react'
import type { HandoutBlank } from '../handout/types'

interface Props {
  blank: HandoutBlank
  busy: boolean
  /** The server's reason for the last refused write, if any. */
  error: string | null
  onSave(answers: string[], matchCase: boolean): void
  onUnblank(): void
  onClose(): void
}

/** One blank's accepted answers (one per line) and whether capitals count. */
export default function BlankEditor({ blank, busy, error, onSave, onUnblank, onClose }: Props) {
  const [text, setText] = useState(blank.answers.join('\n'))
  const [matchCase, setMatchCase] = useState(blank.match_case)
  const lines = text.split('\n').map((l) => l.trim()).filter((l) => l !== '')
  return (
    <div className="hr-editor" role="group" aria-label={`Blank ${blank.number}`}>
      <label className="field">
        Answers, one per line
        <textarea value={text} onChange={(e) => setText(e.target.value)} />
      </label>
      <p>
        <label>
          <input type="checkbox" checked={matchCase} onChange={(e) => setMatchCase(e.target.checked)} />
          {' '}Match case
        </label>
      </p>
      {blank.answered > 0 && (
        <p className="muted">
          {blank.answered === 1 ? '1 student has' : `${blank.answered} students have`} answered this blank.
        </p>
      )}
      {error && <p role="alert" className="error">{error}</p>}
      <div className="row">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => onSave(lines, matchCase)}>
          Save
        </button>
        <button type="button" className="btn" disabled={busy} onClick={onUnblank}>Turn back into text</button>
        <button type="button" className="btn" disabled={busy} onClick={onClose}>Close</button>
      </div>
    </div>
  )
}
