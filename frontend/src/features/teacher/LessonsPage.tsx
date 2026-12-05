import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../../lib/api'
import type { LessonSummary } from '../../lib/types'
import '../../styles/console.css'

/** The teacher's lessons, and a form to start another. */
export default function LessonsPage() {
  const [rows, setRows] = useState<LessonSummary[] | null>(null)
  const [loadError, setLoadError] = useState(false)
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const alive = useRef(true)

  async function reload() {
    const list = await api.teacher.lessons.list()
    if (alive.current) setRows(list)
  }

  useEffect(() => {
    alive.current = true
    reload().catch(() => { if (alive.current) setLoadError(true) })
    return () => { alive.current = false }
  }, [])

  async function create(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.teacher.lessons.create(title.trim())
    } catch (err) {
      if (alive.current) {
        setError(err instanceof ApiError && err.status === 422
          ? 'Give the lesson a title.'
          : "Couldn't create the lesson. Try again.")
        setBusy(false)
      }
      return
    }
    if (!alive.current) return
    setTitle('')
    // The lesson exists now: a failed refresh must not read as a failed create.
    try { await reload() } catch { if (alive.current) setError("Saved, but the list couldn't refresh. Reload the page.") }
    if (alive.current) setBusy(false)
  }

  return (
    <>
      <div className="page-head"><h1>Your lessons</h1></div>

      <form className="card row" onSubmit={create} aria-labelledby="new-lesson-h">
        <h2 id="new-lesson-h" className="basis-full card-title">New lesson</h2>
        <label className="field grow">
          Lesson title
          <input className="input" autoComplete="off" value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <button type="submit" className="btn btn-primary" disabled={title.trim() === '' || busy}>
          Create lesson
        </button>
        {error && <p role="alert" className="error basis-full">{error}</p>}
      </form>

      {loadError && <p role="alert" className="error">Couldn't load your lessons. Reload to try again.</p>}
      {rows && rows.length === 0 && <p className="muted">No lessons yet. Create one above.</p>}
      {rows && rows.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Lesson</th>
              <th scope="col" className="num">Steps</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((l) => (
              <tr key={l.id}>
                <td><Link to={`/teacher/lessons/${l.id}`}>{l.title}</Link></td>
                <td className="num">{l.step_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
