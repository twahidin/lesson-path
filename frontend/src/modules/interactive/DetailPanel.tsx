import { useEffect, useId, useState } from 'react'
import { api, failureMessage } from '../../lib/api'
import type { DashboardStep, InteractiveDetail, StepEvent } from '../../lib/types'
import { figure, spent } from './format'
import { interactiveSummaryText } from './settings'

const POLL_MS = 5000

/** Run `load` now and every 5 seconds until the component goes away; each request is aborted
 *  on cleanup, and nothing is set after it. */
function usePolled<T>(load: (signal: AbortSignal) => Promise<T>, key: string) {
  const [value, setValue] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let alive = true
    const ctrl = new AbortController()
    const tick = () => {
      load(ctrl.signal).then(
        (v) => { if (alive) { setValue(v); setError(null) } },
        (e) => { if (alive) setError(failureMessage(e)) },
      )
    }
    tick()
    const timer = setInterval(tick, POLL_MS)
    return () => { alive = false; ctrl.abort(); clearInterval(timer) }
    // `load` is rebuilt every render; `key` says when it would answer something else.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return { value, error }
}

/** The clock time of an event, in the teacher's own time zone. */
const clock = (at: string) => {
  const d = new Date(at)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString([], { hour12: false })
}

/** One student's events, newest first. `data` comes from the student's page, which the teacher
 *  does not control: it is shown as text and nothing else. */
function Events({ runId, stepId, student }: { runId: number; stepId: number; student: { id: number; name: string } }) {
  const { value, error } = usePolled<StepEvent[]>(
    (signal) => api.teacher.runs.stepEvents(runId, stepId, student.id, { signal }).then((r) => r.events),
    `${runId}/${stepId}/${student.id}`,
  )
  if (error) return <p role="alert" className="error">{error}</p>
  if (!value) return <p className="muted">Loading…</p>
  if (value.length === 0) return <p className="muted">No events yet.</p>
  return (
    <ul className="detail-events" aria-label={`Events for ${student.name}`}>
      {value.map((e, i) => (
        <li key={i}>
          <strong>{e.name}</strong>
          <span className="muted"> {clock(e.at)}</span>
          <code className="detail-data">{JSON.stringify(e.data)}</code>
        </li>
      ))}
    </ul>
  )
}

/** How the class is doing on an interactive, refreshed every 5 seconds while it is on screen:
 *  the class figures, one row per student (with their events on request) and how often each
 *  event name occurred. */
export default function DetailPanel({ runId, step }: { runId: number; step: DashboardStep }) {
  const { value, error } = usePolled<InteractiveDetail>(
    (signal) => api.teacher.runs.stepDetail(runId, step.id, { signal }).then((r) => r.detail),
    `${runId}/${step.id}`,
  )
  const [open, setOpen] = useState<number | null>(null)
  const eventsId = useId()
  if (error && !value) return <p role="alert" className="error">{error}</p>
  if (!value) return <p className="muted">Loading…</p>
  return (
    <div className="detail-panel">
      {error && <p role="alert" className="error">{error}</p>}
      <p>{interactiveSummaryText({ done: value.done, of: value.of, mean_score_pct: value.mean_score_pct })}</p>
      <div className="detail-scroll">
        <table className="table detail-table">
          <caption className="visually-hidden">Students</caption>
          <thead>
            <tr>
              <th scope="col">Student</th><th scope="col">Progress</th><th scope="col">Score</th>
              <th scope="col">Time</th><th scope="col">Last event</th><th scope="col">Events</th>
            </tr>
          </thead>
          <tbody>
            {value.students.map((s) => (
              <tr key={s.id}>
                <td>{s.name}</td>
                <td>
                  {s.completed ? <strong>Done</strong>
                    : s.progress === null ? '—' : `${Math.round(s.progress * 100)}%`}
                </td>
                <td>{s.score !== null && s.max !== null ? `${figure(s.score)}/${figure(s.max)}` : '—'}</td>
                <td>{s.seconds > 0 ? spent(s.seconds) : '—'}</td>
                <td>
                  {s.last_event ? `${s.last_event.name} ${clock(s.last_event.at)}` : '—'}
                  {s.dropped > 0 && <span className="muted">{` · ${s.dropped} dropped`}</span>}
                </td>
                <td>
                  <button
                    type="button" className="btn btn-small"
                    aria-expanded={open === s.id} aria-controls={eventsId}
                    onClick={() => setOpen(open === s.id ? null : s.id)}
                  >
                    {open === s.id ? 'Hide events' : 'Events'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {open !== null && (
        <div id={eventsId}>
          {/* Keyed by student: another student's events start from Loading, never from the last one's. */}
          <Events key={open} runId={runId} stepId={step.id} student={value.students.find((s) => s.id === open) ?? { id: open, name: '' }} />
        </div>
      )}
      <h3 className="detail-sub">Events by name</h3>
      {value.events_by_name.length === 0 ? <p className="muted">No events yet.</p> : (
        <ul className="detail-names" aria-label="Events by name">
          {value.events_by_name.map((e) => <li key={e.name}>{`${e.name} · ${e.count}`}</li>)}
        </ul>
      )}
    </div>
  )
}
