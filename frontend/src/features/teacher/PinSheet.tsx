import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, ApiError } from '../../lib/api'
import type { ClassDetail } from '../../lib/types'
import '../../styles/console.css'
import '../../styles/print.css'

/** A class's sign-in sheet: the code in large type, where to type it, and every student's PIN.
 *  Printable (print.css hides the Print button and the back link). */
export default function PinSheet() {
  const cid = Number(useParams().cid)
  const [cls, setCls] = useState<ClassDetail | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    api.teacher.classes.get(cid).then(
      (c) => { if (!cancelled) setCls(c) },
      (e) => {
        if (cancelled) return
        setError(e instanceof ApiError && e.status === 404
          ? "That class doesn't exist." : "Couldn't load the class. Reload to try again.")
      },
    )
    return () => { cancelled = true }
  }, [cid])

  if (error) return <p role="alert" className="error">{error}</p>
  if (!cls) return null
  const students = [...cls.students].sort((a, b) => a.name.localeCompare(b.name))

  return (
    <div className="pin-sheet">
      <div className="row no-print">
        <Link to={`/teacher/classes/${cid}`}>Back to {cls.name}</Link>
        <button type="button" className="btn btn-primary" onClick={() => window.print()}>Print</button>
      </div>
      <h1>{cls.name}</h1>
      <p className="pin-sheet-code">{cls.code}</p>
      <p>Go to {window.location.origin} and type this code</p>
      {students.length === 0 ? (
        <p className="muted">No students yet.</p>
      ) : (
        <table className="table">
          <thead>
            <tr><th scope="col">Name</th><th scope="col">PIN</th></tr>
          </thead>
          <tbody>
            {students.map((s) => (
              <tr key={s.id}><td>{s.name}</td><td className="pin">{s.pin}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
