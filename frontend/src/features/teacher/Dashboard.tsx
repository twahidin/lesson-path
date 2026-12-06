import { useState } from 'react'
import type { Dashboard as DashboardData, DashboardCell, DashboardStep, DashboardStudent } from '../../lib/types'
import { isStepType, MODULES } from '../../modules/registry'
import StepDetailDialog from './StepDetailDialog'

/** "Step 3 · Title", or "Step 3" for a step with no title (titles are optional). `position` is
 *  the step's 0-based position. */
const stepLabel = (position: number, title: string | undefined) =>
  title ? `Step ${position + 1} · ${title}` : `Step ${position + 1}`

/** A cell's status in words, for a step type with no cell of its own. */
const STATUS: Record<DashboardCell['status'], string> = {
  not_started: '—', opened: 'Opened', in_progress: 'In progress', done: 'Done',
}

/** A student's cell for one step: the step type's own `Cell` when it has one, else the status in
 *  words; a dash for a step the student has no cell for. */
function StepCell({ type, cell }: { type: string; cell: DashboardCell | undefined }) {
  if (!cell) return <>—</>
  const Cell = isStepType(type) ? MODULES[type].Cell : undefined
  return Cell ? <Cell cell={cell} /> : <>{STATUS[cell.status] ?? '—'}</>
}

/** The step's live summary in words, as its module says it; nothing for a step type this device
 *  does not know. */
const hasDetails = (type: string) => isStepType(type) && MODULES[type].DetailPanel !== undefined

const summaryText = (type: string, summary: Record<string, unknown>) =>
  isStepType(type) ? MODULES[type].summaryText(summary) : ''

function where(s: DashboardStudent, titles: Map<number, string>): string {
  if (s.done) return 'Done'
  if (s.view_step === null) return 'Not joined'
  return stepLabel(s.view_step, titles.get(s.view_step))
}

/** Who is in the class, who is online and where each student is, one row per student and one
 *  column per step. Presentation only: the numbers come from the server's dashboard. */
export default function Dashboard({
  runId, dashboard, onDetails,
}: { runId: number; dashboard: DashboardData; onDetails?: () => void }) {
  const [detailsOf, setDetailsOf] = useState<number | null>(null)
  const detailStep: DashboardStep | undefined = dashboard.steps.find((s) => s.id === detailsOf)
  const notes = dashboard.notes
  const titles = new Map(dashboard.steps.map((s) => [s.position, s.title]))
  return (
    <section className="card dash" aria-label="Class dashboard">
      <h2 className="card-title">{dashboard.online} of {dashboard.of} online</h2>
      {dashboard.students.length === 0 ? (
        <p className="muted">No students in this class yet.</p>
      ) : (
        <div className="dash-scroll">
          <table className="table dash-table">
            <caption className="visually-hidden">Students</caption>
            <thead>
              <tr>
                <th scope="col">Student</th>
                <th scope="col">Now on</th>
                {dashboard.steps.map((st) => (
                  <th scope="col" key={st.id}>
                    <span className="dash-step">{stepLabel(st.position, st.title)}</span>
                    <span className="dash-summary">{summaryText(st.type, st.summary)}</span>
                    {hasDetails(st.type) && (
                      <button type="button" className="btn btn-small" onClick={() => setDetailsOf(st.id)}>
                        Details
                      </button>
                    )}
                  </th>
                ))}
                {notes && (
                  <th scope="col">
                    <span className="dash-step">
                      Notes: {notes.filled_pct}% filled, {notes.right_pct}% right
                    </span>
                    <button type="button" className="btn btn-small" onClick={onDetails}>Details</button>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {dashboard.students.map((s) => (
                <tr key={s.id} className={s.stuck ? 'dash-stuck' : undefined}>
                  <td>
                    <span className={`dash-dot ${s.online ? 'is-online' : 'is-offline'}`} aria-hidden="true" />
                    {s.name}
                    <span className="visually-hidden"> {s.online ? 'online' : 'offline'}</span>
                  </td>
                  <td>
                    <span className="dash-where">{where(s, titles)}</span>
                    {s.stuck && <strong className="dash-flag"> Stuck</strong>}
                  </td>
                  {dashboard.steps.map((st) => (
                    <td key={st.id}><StepCell type={st.type} cell={s.steps[String(st.id)]} /></td>
                  ))}
                  {notes && (
                    <td>
                      {s.notes ? `${s.notes.filled} of ${notes.blanks} · ${s.notes.correct} right` : '—'}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {detailStep && (
        <StepDetailDialog
          runId={runId} step={detailStep} onClose={() => setDetailsOf(null)}
          label={`${stepLabel(detailStep.position, detailStep.title)} · details`}
        />
      )}
    </section>
  )
}
