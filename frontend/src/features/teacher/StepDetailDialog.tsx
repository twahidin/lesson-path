import { useEffect, useId, useRef } from 'react'
import type { DashboardStep } from '../../lib/types'
import { isStepType, MODULES } from '../../modules/registry'
import '../../styles/console.css'

/** A step's detail panel in an overlay (its module's `DetailPanel`): Escape and Close shut it,
 *  Close has focus on open, and the panel scrolls inside the viewport. */
export default function StepDetailDialog({
  runId, step, label, onClose,
}: { runId: number; step: DashboardStep; label: string; onClose(): void }) {
  const headingId = useId()
  const closeRef = useRef<HTMLButtonElement>(null)
  useEffect(() => closeRef.current?.focus(), [])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  const Panel = isStepType(step.type) ? MODULES[step.type].DetailPanel : undefined
  return (
    <div className="scrim">
      <div role="dialog" aria-modal="true" aria-labelledby={headingId} className="dialog step-detail">
        <h2 id={headingId} className="card-title">{label}</h2>
        {Panel && <Panel runId={runId} step={step} />}
        <div className="row">
          <button type="button" ref={closeRef} className="btn" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  )
}
