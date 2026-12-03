import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../../lib/api'
import { setTeacherToken } from '../../lib/auth'
import '../../styles/console.css'
import { Wordmark } from './Wordmark'

function messageFor(e: unknown): string {
  if (e instanceof ApiError && e.status === 401) return "That username or password isn't right"
  if (e instanceof ApiError) return 'Something went wrong. Try again.'
  return "Can't reach the server. Try again."
}

export default function LoginPage() {
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const { token } = await api.teacher.login(username.trim(), password)
      setTeacherToken(token)
      navigate('/teacher')
    } catch (err) {
      setError(messageFor(err))
      setBusy(false)
    }
  }

  const ready = username.trim() !== '' && password !== '' && !busy

  return (
    <main className="login">
      <Wordmark />
      <h1>Teacher sign in</h1>
      <form className="card stack" onSubmit={submit}>
        <label className="field">
          Username
          <input
            className="input"
            autoComplete="username"
            autoCapitalize="none"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </label>
        <label className="field">
          Password
          <input
            className="input"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <button type="submit" className="btn btn-primary" disabled={!ready}>Sign in</button>
        {error && <p role="alert" className="error">{error}</p>}
      </form>
    </main>
  )
}
