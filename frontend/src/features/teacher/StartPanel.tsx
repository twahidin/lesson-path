import { useEffect, useId, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../../lib/api'
import type { ClassSummary } from '../../lib/types'

const SAVE_FIRST = 'Save your steps first'

/** "Start with a class": pick one of the teacher's classes and lead this lesson with it. A run
 *  uses the saved steps, so while the editor holds unsaved edits starting is refused. */
export default function StartPanel({ lessonId, unsaved }: { lessonId: number; unsaved: boolean }) {
  const navigate = useNavigate()
  const hintId = useId()
  const [open, setOpen] = useState(false)
  const [classes, setClasses] = useState<ClassSummary[] | null>(null)
  const [cid, setCid] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const alive = useRef(true)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])

  async function show() {
    setOpen(true)
    setError(null)
    try {
      const list = await api.teacher.classes.list()
      if (!alive.current) return
      setClasses(list)
      setCid(list[0] ? String(list[0].id) : '')
    } catch {
      if (alive.current) setError("Couldn't load your classes. Try again.")
    }
  }

  async function start() {
    setBusy(true)
    setError(null)
    try {
      const { id } = await api.teacher.runs.start(lessonId, Number(cid))
      if (alive.current) navigate(`/teacher/runs/${id}`)
    } catch (e) {
      if (!alive.current) return
      setError(e instanceof ApiError && typeof e.detail === 'string' ? e.detail : "Couldn't start the lesson. Try again.")
      setBusy(false)
    }
  }

  if (!open) {
    return (
      <div className="row">
        <button type="button" className="btn btn-primary" disabled={unsaved}
          aria-describedby={unsaved ? hintId : undefined} onClick={() => void show()}>
          Start with a class
        </button>
        {unsaved && <span id={hintId} className="muted">{SAVE_FIRST}</span>}
      </div>
    )
  }
  return (
    <section className="card row" aria-label="Start with a class">
      {classes && classes.length === 0 && <p className="muted">Create a class first.</p>}
      {classes && classes.length > 0 && (
        <>
          <label className="field">
            Class
            <select className="input" value={cid} onChange={(e) => setCid(e.target.value)}>
              {classes.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </label>
          <button type="button" className="btn btn-primary" disabled={busy || cid === '' || unsaved}
            aria-describedby={unsaved ? hintId : undefined} onClick={() => void start()}>
            Start lesson
          </button>
          {unsaved && <span id={hintId} className="muted">{SAVE_FIRST}</span>}
        </>
      )}
      {error && <p role="alert" className="error basis-full">{error}</p>}
    </section>
  )
}
