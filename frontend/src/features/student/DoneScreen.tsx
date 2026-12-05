import type { Step } from '../../lib/types'

interface Props {
  /** The stretch's steps, each with its 0-based position, to look back at. */
  steps: { step: Step; position: number }[]
  onReview(position: number): void
  /** Step back into the stretch's last step. */
  onBack(): void
  busy: boolean
  headingRef: React.Ref<HTMLHeadingElement>
}

/** Shown when the student has finished the stretch and the teacher has not yet moved on. */
export default function DoneScreen({ steps, onReview, onBack, busy, headingRef }: Props) {
  return (
    <section className="learn-center">
      <h1 className="learn-message" ref={headingRef} tabIndex={-1}>Done. Wait for the class.</h1>
      <p className="muted">Look back over the steps you did while you wait.</p>
      <ul className="learn-review">
        {steps.map(({ step, position }) => (
          <li key={step.id}>
            <button type="button" className="btn" onClick={() => onReview(position)}>
              Review {step.title}
            </button>
          </li>
        ))}
      </ul>
      <button type="button" className="btn" disabled={busy} onClick={onBack}>Back</button>
    </section>
  )
}
