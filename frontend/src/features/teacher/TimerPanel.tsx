import type { RunSnapshot } from '../../lib/types'
import TimerTile from '../student/TimerTile'

const PRESETS = [
  { label: '5 min', seconds: 300 },
  { label: '10 min', seconds: 600 },
  { label: '15 min', seconds: 900 },
]

interface Props {
  run: RunSnapshot
  serverOffsetMs: number
  busy: boolean
  onSet(seconds: number): void
  onExtend(seconds: number): void
  onClear(): void
}

/** One timer per run: presets replace it, "+2" adds two minutes, Clear removes it. When it
 *  runs out the tile reads "Time's up"; nothing locks. */
export default function TimerPanel({ run, serverOffsetMs, busy, onSet, onExtend, onClear }: Props) {
  return (
    <section className="card" aria-label="Timer">
      <h2 className="card-title">Timer</h2>
      <div className="row">
        {run.timer
          ? <TimerTile timer={run.timer} serverOffsetMs={serverOffsetMs} />
          : <span className="muted">No timer</span>}
        {PRESETS.map(({ label, seconds }) => (
          <button key={seconds} type="button" className="btn btn-small" disabled={busy}
            onClick={() => onSet(seconds)}>
            {label}
          </button>
        ))}
        <button type="button" className="btn btn-small" disabled={busy || !run.timer}
          onClick={() => onExtend(120)}>
          +2
        </button>
        <button type="button" className="btn btn-small" disabled={busy || !run.timer} onClick={onClear}>
          Clear
        </button>
      </div>
    </section>
  )
}
