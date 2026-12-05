import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../../lib/api'
import type { ClassSummary } from '../../lib/types'
import '../../styles/console.css'

/** The teacher's classes, and a form to start another. */
export default function ClassesPage() {
  const [rows, setRows] = useState<ClassSummary[] | null>(null)
  const [loadError, setLoadError] = useState(false)
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const alive = useRef(true)

  async function reload() {
    const list = await api.teacher.classes.list()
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
      await api.teacher.classes.create(name.trim())
    } catch (err) {
      if (alive.current) {
        setError(err instanceof ApiError && err.status === 422
          ? 'A class name is 1 to 60 characters.'
          : "Couldn't create the class. Try again.")
        setBusy(false)
      }
      return
    }
    if (!alive.current) return
    setName('')
    // The class exists now: a failed refresh must not read as a failed create.
    try { await reload() } catch { if (alive.current) setError("Saved, but the list couldn't refresh. Reload the page.") }
    if (alive.current) setBusy(false)
  }

  return (
    <>
      <div className="page-head"><h1>Your classes</h1></div>

      <form className="card row" onSubmit={create} aria-labelledby="new-class-h">
        <h2 id="new-class-h" className="basis-full card-title">New class</h2>
        <label className="field grow">
          Class name
          <input className="input" autoComplete="off" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <button type="submit" className="btn btn-primary" disabled={name.trim() === '' || busy}>
          Create class
        </button>
        {error && <p role="alert" className="error basis-full">{error}</p>}
      </form>

      {loadError && <p role="alert" className="error">Couldn't load your classes. Reload to try again.</p>}
      {rows && rows.length === 0 && <p className="muted">No classes yet. Create one above.</p>}
      {rows && rows.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Class</th>
              <th scope="col">Code</th>
              <th scope="col" className="num">Students</th>
              <th scope="col">Lesson</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => (
              <tr key={c.id}>
                <td><Link to={`/teacher/classes/${c.id}`}>{c.name}</Link></td>
                <td className="class-code">{c.code}</td>
                <td className="num">{c.student_count}</td>
                <td>{c.live_run_id !== null && <Link to={`/teacher/runs/${c.live_run_id}`}>Live lesson</Link>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
