import { useCallback, useEffect, useRef, useState } from 'react'
import ConfirmDialog from '../../components/ConfirmDialog'
import { api, ApiError } from '../../lib/api'
import type { TeacherAccount } from '../../lib/types'
import '../../styles/console.css'
import { useIsAdmin } from './me'

const date = (iso: string) =>
  new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })

function createMessage(e: unknown): string {
  if (e instanceof ApiError && e.status === 409) return 'That username is taken.'
  if (e instanceof ApiError && e.status === 422) return 'The password must be 1 to 72 characters.'
  return "Couldn't add the teacher. Try again."
}

/** The admin's page: every teacher account, a form to add one, Delete on the plain ones.
 *  The admin account itself comes from the environment and has no Delete. */
export default function AccountsPage() {
  const isAdmin = useIsAdmin()
  const [rows, setRows] = useState<TeacherAccount[] | null>(null)
  const [loadError, setLoadError] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<TeacherAccount | null>(null)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [backupBusy, setBackupBusy] = useState(false)
  const [backupError, setBackupError] = useState(false)
  const alive = useRef(true)

  const reload = useCallback(async () => {
    const list = await api.teacher.accounts.list()
    if (alive.current) setRows(list)
  }, [])

  useEffect(() => {
    alive.current = true
    if (isAdmin) reload().catch(() => { if (alive.current) setLoadError(true) })
    return () => { alive.current = false }
  }, [isAdmin, reload])

  if (!isAdmin) {
    return (
      <>
        <div className="page-head"><h1>Teachers</h1></div>
        <p className="muted">Only the admin can manage teacher accounts.</p>
      </>
    )
  }

  async function add(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.teacher.accounts.create(username.trim(), password)
      await reload()
      if (alive.current) { setUsername(''); setPassword('') }
    } catch (err) {
      if (alive.current) setError(createMessage(err))
    } finally {
      if (alive.current) setBusy(false)
    }
  }

  async function remove(account: TeacherAccount) {
    setDeleteBusy(true)
    setError(null)
    try {
      await api.teacher.accounts.delete(account.id)
      await reload()
    } catch {
      if (alive.current) setError("Couldn't delete the teacher. Try again.")
    } finally {
      if (alive.current) { setDeleteBusy(false); setDeleting(null) }
    }
  }

  async function downloadBackup() {
    setBackupBusy(true)
    setBackupError(false)
    try {
      const blob = await api.teacher.backup()
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `tlp-${new Date().toISOString().slice(0, 16).replace(/[-:]/g, '').replace('T', '-')}.sqlite`
      link.click()
      URL.revokeObjectURL(url)
    } catch {
      if (alive.current) setBackupError(true)
    } finally {
      if (alive.current) setBackupBusy(false)
    }
  }

  const ready = username.trim() !== '' && password !== '' && !busy

  return (
    <>
      <div className="page-head"><h1>Teachers</h1></div>
      <p className="muted">
        Teachers sign in at this address and run their own classes and lessons. Only the admin
        adds or deletes teacher accounts.
      </p>

      <form className="card row" onSubmit={add} aria-labelledby="add-h">
        <h2 id="add-h" className="basis-full card-title">Add a teacher</h2>
        <label className="field grow">
          Username
          <input
            className="input"
            autoComplete="off"
            autoCapitalize="none"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </label>
        <label className="field grow">
          Password
          <input
            className="input"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <button type="submit" className="btn btn-primary" disabled={!ready}>Add teacher</button>
        {error && <p role="alert" className="error basis-full">{error}</p>}
      </form>

      <section className="card row" aria-labelledby="backup-h">
        <h2 id="backup-h" className="basis-full card-title">Backup</h2>
        <p className="muted grow">
          A copy of the whole database. Download one before pushing a change that adds a migration.
        </p>
        <button type="button" className="btn" disabled={backupBusy} onClick={() => void downloadBackup()}>
          Download a backup
        </button>
        {backupError && (
          <p role="alert" className="error basis-full">The backup could not be downloaded. Try again.</p>
        )}
      </section>

      {loadError && <p role="alert" className="error">Couldn't load the teachers. Reload to try again.</p>}
      {rows && (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Username</th>
              <th scope="col">Role</th>
              <th scope="col">Added</th>
              <th scope="col" aria-label="Actions" />
            </tr>
          </thead>
          <tbody>
            {rows.map((a) => (
              <tr key={a.id}>
                <td>{a.username}</td>
                <td>{a.is_admin ? 'Admin' : 'Teacher'}</td>
                <td className="muted">{date(a.created_at)}</td>
                <td className="num">
                  {!a.is_admin && (
                    <button
                      type="button"
                      className="btn btn-small"
                      aria-label={`Delete ${a.username}`}
                      disabled={deleteBusy}
                      onClick={() => setDeleting(a)}
                    >
                      Delete
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {deleting && (
        <ConfirmDialog
          title={`Delete ${deleting.username}?`}
          body="They are signed out at once and can no longer sign in. This can't be undone."
          confirmLabel="Delete teacher"
          busy={deleteBusy}
          onCancel={() => setDeleting(null)}
          onConfirm={() => void remove(deleting)}
        />
      )}
    </>
  )
}
