import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../lib/api'
import type { LiveRunRow } from '../../lib/types'

/** Lessons this teacher is leading right now, each a link back into its console. */
export default function LiveNow() {
  const [rows, setRows] = useState<LiveRunRow[] | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let alive = true
    api.teacher.runs.listLive().then((r) => { if (alive) setRows(r) }, () => { if (alive) setFailed(true) })
    return () => { alive = false }
  }, [])
  if (failed) return <p role="alert" className="error">Couldn't load your live lessons.</p>
  if (!rows || rows.length === 0) return null
  return (
    <section aria-labelledby="live-now-h">
      <h2 id="live-now-h" className="card-title">Live now</h2>
      <ul className="link-list">
        {rows.map((r) => (
          <li key={r.id}><Link to={`/teacher/runs/${r.id}`}>{r.lesson_title} · {r.class_name}</Link></li>
        ))}
      </ul>
    </section>
  )
}
