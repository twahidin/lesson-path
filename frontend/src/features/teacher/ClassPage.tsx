import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import ConfirmDialog from '../../components/ConfirmDialog'
import { api, ApiError } from '../../lib/api'
import type { ClassDetail, StudentRow } from '../../lib/types'
import '../../styles/console.css'

type Pending =
  | { kind: 'reset'; student: StudentRow }
  | { kind: 'remove'; student: StudentRow }
  | { kind: 'delete'; live: boolean | null } // null: could not tell whether a lesson is live

const STALE = "Saved, but the list couldn't refresh. Reload the page."

function problemsOf(e: unknown): string[] | null {
  if (!(e instanceof ApiError) || e.status !== 422) return null
  const d = e.detail
  if (d !== null && typeof d === 'object' && 'problems' in d && Array.isArray(d.problems)) {
    return d.problems.map(String)
  }
  return null
}

/** One class: its code, its students with their PINs, and the ways to change them. */
export default function ClassPage() {
  const cid = Number(useParams().cid)
  const navigate = useNavigate()
  const [cls, setCls] = useState<ClassDetail | null>(null)
  const [missing, setMissing] = useState(false)
  const [loadError, setLoadError] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [stale, setStale] = useState<string | null>(null)
  const [renaming, setRenaming] = useState<string | null>(null)
  const [rosterText, setRosterText] = useState('')
  const [problems, setProblems] = useState<string[]>([])
  const [newName, setNewName] = useState('')
  const [newRef, setNewRef] = useState('')
  const [pending, setPending] = useState<Pending | null>(null)
  const [busy, setBusy] = useState(false)
  const alive = useRef(true)

  const reload = useCallback(async () => {
    const c = await api.teacher.classes.get(cid)
    if (alive.current) setCls(c)
  }, [cid])

  useEffect(() => {
    alive.current = true
    reload().catch((e) => {
      if (!alive.current) return
      if (e instanceof ApiError && e.status === 404) setMissing(true)
      else setLoadError(true)
    })
    return () => { alive.current = false }
  }, [reload])

  /** Refreshes after a write that took effect. A failure here is not the write's failure:
   *  it gets its own message, so nobody retries something that already happened. */
  async function refresh() {
    try {
      await reload()
    } catch {
      if (alive.current) setStale(STALE)
    }
  }

  /** Runs one write: clears the messages, reports a failure of the write in `fail`'s words,
   *  then reloads. Returns whether the write succeeded. */
  async function act(work: () => Promise<void>, fail: (e: unknown) => string): Promise<boolean> {
    setBusy(true)
    setError(null)
    setNotice(null)
    setStale(null)
    try {
      await work()
    } catch (e) {
      if (alive.current) { setError(fail(e)); setBusy(false) }
      return false
    }
    await refresh()
    if (alive.current) setBusy(false)
    return true
  }

  if (missing) return <p role="alert" className="error">That class doesn't exist.</p>
  if (loadError) return <p role="alert" className="error">Couldn't load the class. Reload to try again.</p>
  if (!cls) return null

  const generic = (what: string) => () => `Couldn't ${what}. Try again.`

  async function saveName(e: React.FormEvent) {
    e.preventDefault()
    if (renaming === null) return
    const ok = await act(
      async () => { await api.teacher.classes.rename(cid, renaming.trim()) },
      (err) => (err instanceof ApiError && err.status === 422
        ? 'A class name is 1 to 60 characters.' : "Couldn't rename the class. Try again."),
    )
    if (ok && alive.current) setRenaming(null)
  }

  async function importRoster() {
    setProblems([])
    setBusy(true)
    setError(null)
    setNotice(null)
    setStale(null)
    try {
      await api.teacher.classes.importRoster(cid, rosterText)
    } catch (e) {
      if (!alive.current) return
      const list = problemsOf(e)
      if (list) setProblems(list)
      else setError("Couldn't import the roster. Try again.")
      setBusy(false)
      return
    }
    if (!alive.current) return
    setRosterText('')
    await refresh()
    if (alive.current) setBusy(false)
  }

  async function addOne(e: React.FormEvent) {
    e.preventDefault()
    const ok = await act(
      async () => { await api.teacher.classes.addStudent(cid, newName.trim(), newRef.trim()) },
      (err) => (err instanceof ApiError && err.status === 409
        ? 'That name is already in this class.'
        : err instanceof ApiError && err.status === 422
          ? 'A name is 1 to 40 characters.' : "Couldn't add the student. Try again."),
    )
    if (ok && alive.current) { setNewName(''); setNewRef('') }
  }

  async function confirm() {
    const p = pending
    if (!p) return
    if (p.kind === 'reset') {
      await act(async () => {
        const { pin } = await api.teacher.classes.resetPin(cid, p.student.id)
        if (alive.current) setNotice(`New PIN for ${p.student.name}: ${pin}`)
      }, generic('reset the PIN'))
    } else if (p.kind === 'remove') {
      await act(() => api.teacher.classes.removeStudent(cid, p.student.id), generic('remove the student'))
    } else {
      setBusy(true)
      try {
        await api.teacher.classes.remove(cid)
        navigate('/teacher/classes')
        return
      } catch {
        if (alive.current) setError("Couldn't delete the class. Try again.")
      } finally {
        if (alive.current) setBusy(false)
      }
    }
    if (alive.current) setPending(null)
  }

  /** The delete confirmation says when a live lesson goes with the class; the class list is
   *  where that is known. If it cannot be read the dialog still opens, in softer words. */
  async function askDelete() {
    let live: boolean | null = null
    try {
      live = (await api.teacher.classes.list()).find((c) => c.id === cid)?.live_run_id != null
    } catch { /* ask without knowing */ }
    if (alive.current) setPending({ kind: 'delete', live })
  }

  const dialog = pending && (
    pending.kind === 'reset' ? {
      title: `Reset ${pending.student.name}'s PIN?`,
      body: 'They get a new PIN and the old one stops working. Any lock is cleared.',
      label: 'Reset PIN',
    } : pending.kind === 'remove' ? {
      title: `Remove ${pending.student.name}?`,
      body: "They can no longer sign in, and their work in this class is gone. This can't be undone.",
      label: 'Remove student',
    } : {
      title: `Delete ${cls.name}?`,
      body: "The class, its students and their PINs are deleted."
        + (pending.live === true ? ' Its live lesson will end too.'
          : pending.live === null ? ' If it has a live lesson, that will end too.' : '')
        + " This can't be undone.",
      label: 'Delete class',
    }
  )

  return (
    <>
      <div className="page-head">
        {renaming === null ? (
          <>
            <h1>{cls.name}</h1>
            <button type="button" className="btn btn-small" onClick={() => setRenaming(cls.name)}>Rename</button>
          </>
        ) : (
          <form className="row" onSubmit={(e) => void saveName(e)}>
            <label className="field">
              Class name
              <input className="input" value={renaming} onChange={(e) => setRenaming(e.target.value)} />
            </label>
            <button type="submit" className="btn btn-primary btn-small" disabled={renaming.trim() === '' || busy}>Save</button>
            <button type="button" className="btn btn-small" onClick={() => setRenaming(null)}>Cancel</button>
          </form>
        )}
      </div>
      <p>
        Class code <span className="class-code">{cls.code}</span>
        {' '}<Link to="/teacher/classes">All classes</Link>
        {' '}<Link to={`/teacher/classes/${cid}/pins`}>PIN sheet</Link>
      </p>

      {error && <p role="alert" className="error">{error}</p>}
      {stale && <p role="alert" className="error">{stale}</p>}
      {notice && <p role="status" className="notice">{notice}</p>}

      {cls.students.length === 0 ? (
        <p className="muted">No students yet. Paste a roster below or add one.</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Student ID</th>
              <th scope="col">PIN</th>
              <th scope="col">Status</th>
              <th scope="col" aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {cls.students.map((s) => (
              <tr key={s.id}>
                <td>{s.name}</td>
                <td className="muted">{s.student_ref}</td>
                <td className="pin">{s.pin}</td>
                <td>{s.locked ? <span className="status-locked">Locked</span> : null}</td>
                <td className="num">
                  <div className="row">
                    <button type="button" className="btn btn-small" aria-label={`Reset PIN for ${s.name}`}
                      disabled={busy} onClick={() => setPending({ kind: 'reset', student: s })}>Reset PIN</button>
                    {s.locked && (
                      <button type="button" className="btn btn-small" aria-label={`Unlock ${s.name}`} disabled={busy}
                        onClick={() => void act(() => api.teacher.classes.unlock(cid, s.id), generic('unlock the student'))}>
                        Unlock
                      </button>
                    )}
                    <button type="button" className="btn btn-small" aria-label={`Remove ${s.name}`}
                      disabled={busy} onClick={() => setPending({ kind: 'remove', student: s })}>Remove</button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <section className="card" aria-labelledby="roster-h">
        <h2 id="roster-h" className="card-title">Import a roster</h2>
        <label className="field">
          Roster
          <textarea className="input textarea" value={rosterText} onChange={(e) => setRosterText(e.target.value)} />
        </label>
        <p className="muted">Paste names, one per line, or two columns copied from Excel (name, student ID)</p>
        {problems.length > 0 && (
          <div role="alert" className="error">
            <p>Nothing was imported. Fix these lines and try again.</p>
            <ul className="problems">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
          </div>
        )}
        <button type="button" className="btn btn-primary" disabled={rosterText.trim() === '' || busy}
          onClick={() => void importRoster()}>Import</button>
      </section>

      <form className="card row" onSubmit={(e) => void addOne(e)} aria-labelledby="add-h">
        <h2 id="add-h" className="basis-full card-title">Add one student</h2>
        <label className="field grow">
          Name
          <input className="input" autoComplete="off" value={newName} onChange={(e) => setNewName(e.target.value)} />
        </label>
        <label className="field grow">
          Student ID
          <input className="input" autoComplete="off" value={newRef} onChange={(e) => setNewRef(e.target.value)} />
        </label>
        <button type="submit" className="btn btn-primary" disabled={newName.trim() === '' || busy}>Add student</button>
      </form>

      <p>
        <button type="button" className="btn" onClick={() => void askDelete()}>Delete class</button>
      </p>

      {pending && dialog && (
        <ConfirmDialog
          title={dialog.title}
          body={dialog.body}
          confirmLabel={dialog.label}
          busy={busy}
          onCancel={() => setPending(null)}
          onConfirm={() => void confirm()}
        />
      )}
    </>
  )
}
