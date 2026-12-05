import type { RunSnapshot } from '../../lib/types'
import { accessOf } from './access'

interface Props {
  run: RunSnapshot
  /** The 0-based step on screen, or null on the Done screen. */
  shown: number | null
  onReview(position: number): void
  onOpen(position: number): void
  disabled: boolean
}

/** Every step of the lesson, in order. Review steps (done) are buttons that look back. Open steps
 *  are buttons only inside a stretch, where the student chooses their own order; when the teacher
 *  leads, the current step is display-only. Locked steps are never interactive. Each carries its
 *  state in its accessible name. */
export default function StepBar({ run, shown, onReview, onOpen, disabled }: Props) {
  return (
    <nav aria-label="Lesson steps">
      <ol className="stepbar">
        {run.steps.map((step, i) => {
          const access = accessOf(run, i)
          const base = `Step ${i + 1}, ${step.title}`
          const body = (
            <>
              <span className="stepbar-n" aria-hidden="true">{i + 1}</span>
              <span className="stepbar-title" aria-hidden="true">{step.title}</span>
            </>
          )
          const cls = `stepbar-step stepbar-${access}${i === shown ? ' stepbar-shown' : ''}`
          if (access === 'review') {
            return (
              <li key={step.id}>
                <button type="button" className={cls} aria-label={`${base}, done`}
                  aria-current={i === shown ? 'step' : undefined} onClick={() => onReview(i)}>
                  {body}
                </button>
              </li>
            )
          }
          if (access === 'open' && run.stretch) {
            return (
              <li key={step.id}>
                <button type="button" className={cls} aria-label={base} disabled={disabled}
                  aria-current={i === shown ? 'step' : undefined} onClick={() => onOpen(i)}>
                  {body}
                </button>
              </li>
            )
          }
          return (
            <li key={step.id}>
              <span role="group" className={cls}
                aria-label={`${base}, ${access === 'open' ? 'current' : 'locked'}`}
                aria-current={i === shown ? 'step' : undefined}>
                {body}
              </span>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
