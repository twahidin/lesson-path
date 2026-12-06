import type { Dashboard as DashboardData, DashboardCell, DashboardStudent } from '../../lib/types'

/** The step's live summary in words. Slides report `viewed` of `of`; a step type without that
 *  shape shows nothing rather than a guess. */
function summaryText(summary: Record<string, unknown>): string {
  const { viewed, of } = summary
  return typeof viewed === 'number' && typeof of === 'number' ? `${viewed} of ${of} viewed` : ''
}

/** "Step 3 · Title", or "Step 3" for a step with no title (titles are optional). `position` is
 *  the step's 0-based position. */
const stepLabel = (position: number, title: string | undefined) =>
  title ? `Step ${position + 1} · ${title}` : `Step ${position + 1}`

/** A student's cell: "Opened" once they have reached the step, else a dash. (Task 14 gives each
 *  step type its own cell.) */
const cellText = (cell: DashboardCell | undefined) =>
  cell && cell.status !== 'not_started' ? 'Opened' : '—'

function where(s: DashboardStudent, titles: Map<number, string>): string {
  if (s.done) return 'Done'
  if (s.view_step === null) return 'Not joined'
  return stepLabel(s.view_step, titles.get(s.view_step))
}

/** Who is in the class, who is online and where each student is, one row per student and one
 *  column per step. Presentation only: the numbers come from the server's dashboard. */
export default function Dashboard({
  dashboard, onDetails,
}: { dashboard: DashboardData; onDetails?: () => void }) {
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
                    <span className="dash-summary">{summaryText(st.summary)}</span>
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
                    <td key={st.id}>{cellText(s.steps[String(st.id)])}</td>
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
    </section>
  )
}
