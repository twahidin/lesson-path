import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import ConfirmDialog from '../../components/ConfirmDialog'
import { api, BASE, failureMessage } from '../../lib/api'
import { useRunPoll } from '../../lib/runPoll'
import type { RunSnapshot } from '../../lib/types'
import '../../styles/console.css'
import ControlBar, { slideIndexes } from './ControlBar'
import Dashboard from './Dashboard'
import NotesDetail from './NotesDetail'
import StretchPanel from './StretchPanel'
import TimerPanel from './TimerPanel'
import { useRunMove } from './useRunMove'

/** The teacher's console for one live lesson: position, speaker notes, stretches, the timer,
 *  and ending it. Writes answer the new snapshot, which is applied at once; the poll keeps
 *  the page true when another window moves the lesson. */
export default function RunPage() {
  const rid = Number(useParams().rid)
  const { run, dashboard, serverOffsetMs, offline, missing, apply } = useRunPoll(rid)
  const move = useRunMove(rid, run, apply)
  const [notes, setNotes] = useState<{ position: number; notes: string }[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [confirmEnd, setConfirmEnd] = useState(false)
  const [confirmRelease, setConfirmRelease] = useState(false)
  const [showNotes, setShowNotes] = useState(false)
  const [notesFailed, setNotesFailed] = useState(false)
  const alive = useRef(true)

  // Notes never change during a run, so they are read once (again on Try again).
  const loadNotes = useCallback(() => {
    setNotesFailed(false)
    api.teacher.runs.notes(rid).then(
      (n) => { if (alive.current) setNotes(n) },
      () => { if (alive.current) setNotesFailed(true) },
    )
  }, [rid])

  useEffect(() => {
    alive.current = true
    loadNotes()
    return () => { alive.current = false }
  }, [loadNotes])

  /** One write: shows its refusal in the server's words, applies the answered snapshot. */
  async function write(work: () => Promise<{ run: RunSnapshot }>): Promise<boolean> {
    setBusy(true)
    setError(null)
    try {
      const res = await work()
      if (alive.current) apply({ run: res.run })
      return true
    } catch (e) {
      if (alive.current) setError(failureMessage(e))
      return false
    } finally {
      if (alive.current) setBusy(false)
    }
  }

  async function step(direction: 'next' | 'back') {
    setError(null)
    const refusal = await move(direction)
    if (refusal && alive.current) setError(refusal)
  }

  if (missing) {
    return (
      <>
        <p role="alert" className="error">This lesson was not found.</p>
        <Link to="/teacher">Back to your workspace</Link>
      </>
    )
  }
  if (!run) return <p className="muted">Loading…</p>

  const ended = run.status !== 'live'
  const slide = run.slides[run.current_slide]
  const note = notes?.find((n) => n.position === run.current_slide + 1)?.notes ?? ''

  return (
    <>
      <div className="page-head">
        <h1>{run.title}</h1>
        <Link to="/teacher">All lessons</Link>
      </div>
      {offline && <p role="status" className="error">Connection lost. Trying again.</p>}
      {error && <p role="alert" className="error">{error}</p>}

      {ended ? (
        <section className="card" aria-label="Ended">
          <p className="run-position">This lesson has ended</p>
          <button type="button" className="btn" disabled={busy}
            onClick={() => void write(() => api.teacher.runs.reopen(rid))}>
            Reopen
          </button>
        </section>
      ) : (
        <>
          <ControlBar
            run={run}
            busy={busy}
            onBack={() => void step('back')}
            onNext={() => void step('next')}
            onEnd={() => setConfirmEnd(true)}
            // No noopener, on purpose: tokens live in sessionStorage only, and a window opened
            // from this one inherits a copy of it, which keeps the projector window signed in.
            // Both pages are same-origin and ours, so there is no tabnabbing risk.
            onOpenProjector={() => window.open(`/teacher/runs/${rid}/present`, '_blank')}
          />
          <div className="run-view">
            <div className="run-now">
              {slide && <img className="run-thumb" src={`${BASE}${slide.thumb}`} alt={`Slide ${run.current_slide + 1}`} />}
              <ul className="run-strip" aria-label="Slides in this step">
                {slideIndexes(run, run.current_step).map((i) => (
                  <li key={i}>
                    <button type="button" aria-label={`Go to slide ${i + 1}`} aria-current={i === run.current_slide}
                      className="run-strip-btn" disabled={busy}
                      onClick={() => void write(() => api.teacher.runs.goto(rid, run.current_step, i))}>
                      <img src={`${BASE}${run.slides[i].thumb}`} alt="" />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
            <section className="card run-notes" aria-label="Speaker notes">
              <h2 className="card-title">Speaker notes</h2>
              {notesFailed ? (
                <>
                  <p className="error">Couldn't load the speaker notes.</p>
                  <button type="button" className="btn btn-small" onClick={loadNotes}>Try again</button>
                </>
              ) : (
                <p>{note || (notes && <span className="muted">No notes for this slide.</span>)}</p>
              )}
            </section>
          </div>
          <StretchPanel
            // a new stretch state starts the pickers afresh: nothing chosen for the last stretch
            // may carry into the next one
            key={run.stretch ? `${run.stretch.first}-${run.stretch.last}` : 'none'}
            run={run}
            busy={busy}
            onOpen={(first, last) => void write(() => api.teacher.runs.openStretch(rid, first, last))}
            onClose={(to) => void write(() => api.teacher.runs.closeStretch(rid, to))}
          />
          <TimerPanel
            run={run}
            serverOffsetMs={serverOffsetMs}
            busy={busy}
            onSet={(s) => void write(() => api.teacher.runs.setTimer(rid, s))}
            onExtend={(s) => void write(() => api.teacher.runs.extendTimer(rid, s))}
            onClear={() => void write(() => api.teacher.runs.clearTimer(rid))}
          />
        </>
      )}

      {run.handout && (
        <section className="card" aria-label="Handout answers">
          {run.answers_released ? (
            <p role="status">Answers released</p>
          ) : (
            <button type="button" className="btn" disabled={busy} onClick={() => setConfirmRelease(true)}>
              Release answers
            </button>
          )}
        </section>
      )}

      {dashboard && <Dashboard runId={rid} dashboard={dashboard} onDetails={() => setShowNotes(true)} />}
      {showNotes && <NotesDetail rid={rid} onClose={() => setShowNotes(false)} />}

      {confirmRelease && (
        <ConfirmDialog
          title="Release the answers?"
          body="Students will see which answers are right, and their notes become read-only."
          busy={busy}
          confirmLabel="Release"
          onCancel={() => setConfirmRelease(false)}
          onConfirm={() => { setConfirmRelease(false); void write(() => api.teacher.runs.release(rid)) }}
        />
      )}

      {confirmEnd && (
        <ConfirmDialog
          title="End the lesson?"
          body="Students will see that the lesson has ended. You can reopen it later."
          busy={busy}
          confirmLabel="End lesson"
          onCancel={() => setConfirmEnd(false)}
          onConfirm={() => { setConfirmEnd(false); void write(() => api.teacher.runs.end(rid)) }}
        />
      )}
    </>
  )
}
