import { useCallback, useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { usePreloadSlides } from '../../lib/preload'
import { useRunPoll } from '../../lib/runPoll'
import { isStepType, MODULES } from '../../modules/registry'
import '../../styles/console.css'
import { useRunMove } from './useRunMove'

const NOTICE_MS = 2000
/** A click this soon after the window gained focus is the click that focused it. */
const FOCUS_GRACE_MS = 500
const NEXT = new Set(['ArrowRight', ' ', 'PageDown'])
const BACK = new Set(['ArrowLeft', 'PageUp'])

/** The projector: the current step's view and nothing else, full-viewport. A key or a click
 *  moves the lesson like Next and Back on the console, so the teacher can drive from here.
 *  The key f (or the button) toggles full screen. */
export default function PresenterPage() {
  const rid = Number(useParams().rid)
  const { run, apply } = useRunPoll(rid)
  usePreloadSlides(run)
  const rawMove = useRunMove(rid, run, apply)
  const focusedAt = useRef(Number.NEGATIVE_INFINITY)
  useEffect(() => {
    const onFocus = () => { focusedAt.current = Date.now() }
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [])
  const [notice, setNotice] = useState<string | null>(null)
  const noticeTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  useEffect(() => () => clearTimeout(noticeTimer.current), [])

  // A refused press says why for a moment, so a teacher driving from here is not left
  // wondering; a newer refusal restarts the two seconds.
  const move = useCallback(async (direction: 'next' | 'back') => {
    const refusal = await rawMove(direction)
    if (!refusal) return
    clearTimeout(noticeTimer.current)
    setNotice(refusal)
    noticeTimer.current = setTimeout(() => setNotice(null), NOTICE_MS)
  }, [rawMove])

  const toggleFullscreen = useCallback(() => {
    // A refusal (no user gesture, or the browser has no full screen) leaves the page as it is.
    const result = document.fullscreenElement
      ? document.exitFullscreen?.()
      : document.documentElement.requestFullscreen?.()
    result?.catch(() => undefined)
  }, [])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'f' || e.key === 'F') { e.preventDefault(); toggleFullscreen() }
      else if (NEXT.has(e.key)) { e.preventDefault(); void move('next') }
      else if (BACK.has(e.key)) { e.preventDefault(); void move('back') }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [move, toggleFullscreen])

  const step = run?.steps[run.current_step]
  const View = step && isStepType(step.type) ? MODULES[step.type].ProjectorView : null
  return (
    <div
      className="presenter"
      onClick={() => { if (Date.now() - focusedAt.current >= FOCUS_GRACE_MS) void move('next') }}
    >
      {/* Keyed by step: two interactives in a row (even of one file) get a fresh frame each, so
          one's preview memory never answers the next one's load. */}
      {run && step && View && run.status === 'live' && <View key={step.id} step={step} run={run} />}
      <button
        type="button"
        className="presenter-fullscreen"
        onClick={(e) => { e.stopPropagation(); toggleFullscreen() }}
      >
        Full screen
      </button>
      {notice && <p className="presenter-notice" role="status">{notice}</p>}
      {run && run.status !== 'live' && <p className="presenter-ended">This lesson has ended</p>}
    </div>
  )
}
