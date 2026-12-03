import { useEffect, useId, useRef } from 'react'
import '../styles/console.css'

interface Props {
  title: string
  body: string
  busy: boolean
  /** The confirming button's text; "Continue" unless the action deserves its own verb. */
  confirmLabel?: string
  onConfirm(): void
  onCancel(): void
}

/** A modal yes/no. Focus starts on Cancel, so a stray Enter never confirms; Escape cancels. */
export default function ConfirmDialog({ title, body, busy, confirmLabel = 'Continue', onConfirm, onCancel }: Props) {
  const cancelRef = useRef<HTMLButtonElement>(null)
  const headingId = useId()
  useEffect(() => cancelRef.current?.focus(), [])
  // On the document, not the dialog: focus may be anywhere (or on the body) when Escape is hit.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onCancel() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onCancel])
  return (
    <div className="scrim">
      <div role="dialog" aria-modal="true" aria-labelledby={headingId} className="dialog">
        <h2 id={headingId} className="card-title">{title}</h2>
        <p>{body}</p>
        <div className="row">
          <button type="button" ref={cancelRef} className="btn" onClick={onCancel}>Cancel</button>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={onConfirm}>
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}
