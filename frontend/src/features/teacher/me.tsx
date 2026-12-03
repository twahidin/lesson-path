import { createContext, useContext, useEffect, useState } from 'react'
import { api } from '../../lib/api'
import type { TeacherMe } from '../../lib/types'

/** Who holds the teacher token, or null while unknown (loading, or the request failed;
 *  a 401 is already handled by `RequireAuth`). Null reads as "not the admin": the admin's
 *  controls appear once the answer is in, never before. */
export const MeContext = createContext<TeacherMe | null>(null)

export const useMe = () => useContext(MeContext)
export const useIsAdmin = () => useContext(MeContext)?.is_admin === true

export function MeProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<TeacherMe | null>(null)
  useEffect(() => {
    let cancelled = false
    api.teacher.me().then(
      (m) => { if (!cancelled) setMe(m) },
      () => { /* RequireAuth handles a 401; anything else leaves the admin controls hidden */ },
    )
    return () => { cancelled = true }
  }, [])
  return <MeContext.Provider value={me}>{children}</MeContext.Provider>
}
