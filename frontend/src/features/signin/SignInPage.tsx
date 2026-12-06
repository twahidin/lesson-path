import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../../lib/api'
import { setStudentMe, setStudentToken } from '../../lib/auth'
import { clearDrafts } from '../../lib/drafts'
import { PRODUCT_NAME } from '../../lib/product'

const PIN_LENGTH = 4
const DIGITS = ['1', '2', '3', '4', '5', '6', '7', '8', '9']

interface Pupil { id: number; name: string }
type Step =
  | { kind: 'code' }
  | { kind: 'names'; className: string; students: Pupil[] }
  | { kind: 'pin'; className: string; students: Pupil[]; who: Pupil }

function pinMessage(e: unknown): string {
  if (e instanceof ApiError && e.status === 401) {
    const left = (e.body as { tries_left?: number } | null)?.tries_left
    const base = "That PIN isn't right"
    if (typeof left !== 'number') return base
    return `${base}. ${left} ${left === 1 ? 'try' : 'tries'} left.`
  }
  if (e instanceof ApiError && e.status === 423) return e.message
  if (e instanceof ApiError && e.status === 404) return e.message
  return "Can't reach the server. Try again."
}

function codeMessage(e: unknown): string {
  if (e instanceof ApiError && e.status === 404) return 'No class has that code'
  if (e instanceof ApiError) return 'Something went wrong. Try again.'
  return "Can't reach the server. Try again."
}

export default function SignInPage() {
  const navigate = useNavigate()
  const [step, setStep] = useState<Step>({ kind: 'code' })
  const [code, setCode] = useState('')
  const [pin, setPin] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function lookup(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const found = await api.signin.lookup(code)
      setStep({ kind: 'names', className: found.class_name, students: found.students })
    } catch (err) {
      setError(codeMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function submit(who: Pupil, digits: string) {
    setBusy(true)
    setError(null)
    try {
      const res = await api.signin.signIn(code, who.id, digits)
      // Drafts left in this tab are someone else's (or an old session's): never load or save them
      // as this student's.
      clearDrafts()
      setStudentToken(res.token)
      setStudentMe({ id: res.student.id, name: res.student.name, className: res.class_name })
      navigate('/learn')
    } catch (err) {
      setError(pinMessage(err))
      setPin('')
      setBusy(false)
    }
  }

  function press(who: Pupil, digit: string) {
    if (busy || pin.length >= PIN_LENGTH) return
    const next = pin + digit
    setPin(next)
    setError(null)
    if (next.length === PIN_LENGTH) void submit(who, next)
  }

  function back() {
    if (step.kind !== 'pin') return
    setStep({ kind: 'names', className: step.className, students: step.students })
    setPin('')
    setError(null)
  }

  return (
    <main className="login signin">
      <p className="wordmark">
        <span className="wordmark-mark" aria-hidden="true" />
        {PRODUCT_NAME}
      </p>

      {step.kind === 'code' && (
        <>
          <h1>Join your class</h1>
          <form className="card stack" onSubmit={lookup}>
            <label className="field">
              Class code
              <input
                className="input signin-code"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </label>
            <button type="submit" className="btn btn-primary" disabled={code.trim() === '' || busy}>
              Continue
            </button>
            {error && <p role="alert" className="error">{error}</p>}
          </form>
        </>
      )}

      {step.kind === 'names' && (
        <>
          <h1>{step.className}</h1>
          <p className="muted">Tap your name.</p>
          <ul className="signin-names">
            {step.students.map((s) => (
              <li key={s.id}>
                <button
                  type="button"
                  className="btn signin-name"
                  onClick={() => { setStep({ ...step, kind: 'pin', who: s }); setPin(''); setError(null) }}
                >
                  {s.name}
                </button>
              </li>
            ))}
          </ul>
          <button type="button" className="btn btn-small" onClick={() => { setStep({ kind: 'code' }); setError(null) }}>
            Different class
          </button>
        </>
      )}

      {step.kind === 'pin' && (
        <>
          <h1>Hi {step.who.name}</h1>
          <p className="muted">Enter your 4-digit PIN.</p>
          <div className="pin-dots" role="status" aria-live="polite">
            {Array.from({ length: PIN_LENGTH }, (_, i) => (
              <span key={i} className={`pin-dot${i < pin.length ? ' pin-dot-on' : ''}`} aria-hidden="true" />
            ))}
            <span className="sr-only">{pin.length} of {PIN_LENGTH} digits entered</span>
          </div>
          {error && <p role="alert" className="error">{error}</p>}
          <div className="pin-pad">
            {DIGITS.map((d) => (
              <button key={d} type="button" className="btn pin-key" disabled={busy} onClick={() => press(step.who, d)}>
                {d}
              </button>
            ))}
            <button
              type="button" className="btn pin-key" aria-label="Clear PIN" disabled={busy}
              onClick={() => setPin('')}
            >
              Clear
            </button>
            <button type="button" className="btn pin-key" disabled={busy} onClick={() => press(step.who, '0')}>
              0
            </button>
            <button
              type="button" className="btn pin-key" aria-label="Delete last digit" disabled={busy}
              onClick={() => setPin((p) => p.slice(0, -1))}
            >
              Back
            </button>
          </div>
          <button type="button" className="btn btn-small" onClick={back}>Not you?</button>
        </>
      )}
    </main>
  )
}
