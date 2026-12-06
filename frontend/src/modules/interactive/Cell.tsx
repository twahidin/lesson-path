import type { DashboardCell } from '../../lib/types'

/** Time on screen: whole minutes, or seconds under one. */
const spent = (seconds: number) => (seconds >= 60 ? `${Math.floor(seconds / 60)} min` : `${seconds} s`)

/** A figure as a teacher reads it: at most one decimal place. */
const figure = (n: number) => String(Math.round(n * 10) / 10)

const WORDS: Record<DashboardCell['status'], string> = {
  not_started: '—', opened: 'Opened', in_progress: 'In progress', done: 'Done',
}

/** A student's interactive: a progress bar, the last score ("7/10"), Done, and the time it was
 *  on their screen. A cell with no figures says how far they got in words. */
export default function Cell({ cell }: { cell: DashboardCell }) {
  if (cell.status === 'not_started') return <>{WORDS.not_started}</>
  const scored = cell.score !== null && cell.max !== null
  const figures = cell.progress !== null || scored
  return (
    <span className="dash-cell">
      {cell.progress !== null && (
        <progress className="dash-progress" aria-label="Progress" value={cell.progress} max={1} />
      )}
      {scored && <span>{`${figure(cell.score!)}/${figure(cell.max!)}`}</span>}
      {cell.status === 'done' ? <strong>Done</strong> : !figures && <span>{WORDS[cell.status]}</span>}
      {cell.seconds > 0 && <span className="muted">{spent(cell.seconds)}</span>}
    </span>
  )
}
