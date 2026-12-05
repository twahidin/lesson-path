import { useState } from 'react'
import type { RunSnapshot } from '../../lib/types'

interface Props {
  run: RunSnapshot
  busy: boolean
  onOpen(first: number, last: number): void
  onClose(to: number): void
}

const label = (run: RunSnapshot, i: number) => `${i + 1} · ${run.steps[i].title || 'Untitled'}`

function Options({ run }: { run: RunSnapshot }) {
  return run.steps.map((_, i) => <option key={i} value={i}>{label(run, i)}</option>)
}

/** Open a stretch (students work through a range of steps at their own pace), or, while one
 *  is open, bring everyone back. Labels are 1-based; values are 0-based step positions. */
export default function StretchPanel({ run, busy, onOpen, onClose }: Props) {
  const [first, setFirst] = useState(run.current_step)
  const [last, setLast] = useState(run.current_step)
  const stretch = run.stretch
  const lastStep = run.steps.length - 1
  // Where "Bring everyone back" goes unless changed: the step after the stretch.
  const after = stretch ? Math.min(stretch.last + 1, lastStep) : 0
  const [to, setTo] = useState<number | null>(null)

  if (stretch) {
    const span = stretch.first === stretch.last
      ? `step ${stretch.first + 1}` : `steps ${stretch.first + 1}–${stretch.last + 1}`
    return (
      <section className="card" aria-label="Stretch">
        <p className="run-stretch">Students are working through {span}</p>
        <div className="row">
          <label className="field">
            Bring them back to
            <select className="input" value={to ?? after} onChange={(e) => setTo(Number(e.target.value))}>
              <Options run={run} />
            </select>
          </label>
          <button type="button" className="btn btn-primary" disabled={busy}
            onClick={() => onClose(to ?? after)}>
            Bring everyone back
          </button>
        </div>
      </section>
    )
  }

  return (
    <section className="card" aria-label="Stretch">
      <h2 className="card-title">Stretch</h2>
      <div className="row">
        <label className="field">
          First step
          <select className="input" value={first} onChange={(e) => setFirst(Number(e.target.value))}>
            <Options run={run} />
          </select>
        </label>
        <label className="field">
          Last step
          <select className="input" value={last} onChange={(e) => setLast(Number(e.target.value))}>
            <Options run={run} />
          </select>
        </label>
        <button type="button" className="btn" disabled={busy || first > last}
          onClick={() => onOpen(first, last)}>
          Open a stretch
        </button>
      </div>
    </section>
  )
}
