import { useState } from 'react'
import { BASE } from '../../lib/api'
import type { DeckView } from '../../lib/types'

interface Props {
  deck: DeckView | null
  busy: boolean
  /** An upload or refresh message to show (the server's own words for a refused upload). */
  error: string | null
  onUpload(file: File): void
}

/** The lesson's PowerPoint: upload, conversion status and the slides with their notes. */
export default function DeckPanel({ deck, busy, error, onUpload }: Props) {
  // A re-selected file is a new change event only if the input was cleared first.
  const [inputKey, setInputKey] = useState(0)
  const converting = deck?.status === 'converting'
  const slides = deck?.slides ?? []
  return (
    <section className="card" aria-labelledby="deck-h">
      <h2 id="deck-h" className="card-title">Slides</h2>
      <div className="row">
        <label className="btn">
          Upload PowerPoint
          <input
            key={inputKey}
            className="visually-hidden"
            type="file"
            accept=".pptx"
            disabled={busy || converting}
            onChange={(e) => {
              const file = e.target.files?.[0]
              setInputKey((k) => k + 1)
              if (file) onUpload(file)
            }}
          />
        </label>
        <p className="muted basis-full">Click animations show as the finished slide, and videos don't play.</p>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      {converting && <p role="status">{slides.length > 0 ? 'Converting the new deck…' : 'Converting…'}</p>}
      {deck?.status === 'failed' && <p className="error">{deck.error ?? "That deck couldn't be converted."}</p>}
      {slides.length > 0 && (
        <ol className="deck-grid">
          {slides.map((s) => (
            <li key={s.position}>
              <div className="deck-num">{s.position}</div>
              <img className="deck-thumb" src={`${BASE}${s.thumb}`} alt={`Slide ${s.position}`} />
              {s.notes && (
                <details className="deck-notes">
                  <summary>Notes</summary>
                  <p>{s.notes}</p>
                </details>
              )}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
