import { useEffect } from 'react'
import { useParams } from 'react-router-dom'
import { useRunPoll } from '../../lib/runPoll'
import { isStepType, MODULES } from '../../modules/registry'
import '../../styles/console.css'
import { useRunMove } from './useRunMove'

const NEXT = new Set(['ArrowRight', ' ', 'PageDown'])
const BACK = new Set(['ArrowLeft', 'PageUp'])

/** The projector: the current step's view and nothing else, full-viewport. A key or a click
 *  moves the lesson like Next and Back on the console, so the teacher can drive from here. */
export default function PresenterPage() {
  const rid = Number(useParams().rid)
  const { run, apply } = useRunPoll(rid)
  const move = useRunMove(rid, run, apply)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (NEXT.has(e.key)) { e.preventDefault(); void move('next') }
      else if (BACK.has(e.key)) { e.preventDefault(); void move('back') }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [move])

  const step = run?.steps[run.current_step]
  const View = step && isStepType(step.type) ? MODULES[step.type].ProjectorView : null
  return (
    <div className="presenter" onClick={() => void move('next')}>
      {run && step && View && run.status === 'live' && <View step={step} run={run} />}
      {run && run.status !== 'live' && <p className="presenter-ended">This lesson has ended</p>}
    </div>
  )
}
