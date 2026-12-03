import { useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { getToken, type Scope } from '../lib/auth'

/** Renders its children while the scope's token is held. A missing token, or a
 *  `tlp:unauthorized` event for this scope (fired by lib/api.ts on any 401), sends the
 *  visitor to the sign-in page (student) or the teacher login. An event for the
 *  other scope is ignored: one session ending never ends the other. */
export function RequireAuth({ scope, children }: { scope: Scope; children: React.ReactNode }) {
  const [token, setToken] = useState(() => getToken(scope))

  useEffect(() => {
    const onEvent = (e: Event) => {
      if ((e as CustomEvent<{ scope: Scope }>).detail.scope === scope) setToken(null)
    }
    window.addEventListener('tlp:unauthorized', onEvent)
    return () => window.removeEventListener('tlp:unauthorized', onEvent)
  }, [scope])

  if (!token) return <Navigate to={scope === 'teacher' ? '/teacher/login' : '/'} replace />
  return <>{children}</>
}
