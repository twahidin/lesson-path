import type { RunSnapshot } from '../../lib/types'
import { readSlidesSettings } from '../../modules/slides/settings'

/** The slides of a step as 0-based indexes into the deck: its 1-based range, clamped to the
 *  deck. Empty for a step that is not slides or has no usable range. */
export function slideIndexes(run: RunSnapshot, stepIndex: number): number[] {
  const step = run.steps[stepIndex]
  if (!step || step.type !== 'slides') return []
  const { first, last } = readSlidesSettings(step.settings)
  const lo = Math.max(0, first - 1)
  const hi = Math.min(run.slides.length - 1, last - 1)
  return Array.from({ length: Math.max(0, hi - lo + 1) }, (_, i) => lo + i)
}

interface Props {
  run: RunSnapshot
  busy: boolean
  onBack(): void
  onNext(): void
  onEnd(): void
  onOpenProjector(): void
}

/** Where the lesson is, and the buttons that move it. */
export default function ControlBar({ run, busy, onBack, onNext, onEnd, onOpenProjector }: Props) {
  const step = run.steps[run.current_step]
  const range = slideIndexes(run, run.current_step)
  const within = range.indexOf(run.current_slide)
  const position = `Step ${run.current_step + 1} of ${run.steps.length}`
    + (range.length > 0 ? ` · Slide ${Math.max(within, 0) + 1} of ${range.length}` : '')
  return (
    <section className="card run-bar" aria-label="Lesson controls">
      <div className="run-where">
        <p className="run-position">{position}</p>
        {step && <p className="run-step-title">{step.title}</p>}
      </div>
      <div className="row">
        <button type="button" className="btn" disabled={busy} onClick={onBack}>Back</button>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={onNext}>Next</button>
        <button type="button" className="btn" onClick={onOpenProjector}>Open projector view</button>
        <button type="button" className="btn" onClick={onEnd}>End lesson</button>
      </div>
    </section>
  )
}
