import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { HandoutContext } from '../handout/HandoutContext'
import { useHandout } from '../handout/useHandout'
import { api, ApiError } from '../../lib/api'
import { getStudentMe } from '../../lib/auth'
import { usePreloadSlides } from '../../lib/preload'
import { PRODUCT_NAME } from '../../lib/product'
import { useStudentPoll } from '../../lib/studentPoll'
import type { MemberSnapshot, RunSnapshot, StudentState } from '../../lib/types'
import { isStepType, MODULES } from '../../modules/registry'
import { accessOf, viewPosition } from './access'
import DoneScreen from './DoneScreen'
import NotesPanel from './NotesPanel'
import StepBar from './StepBar'
import TimerTile from './TimerTile'
import WaitingScreen from './WaitingScreen'

export default function StudentApp() {
  const { run, me, runId, ended, offline, className, serverOffsetMs, polls, apply } = useStudentPoll()
  const who = getStudentMe()
  // Where the lesson puts its header controls (the Notes button): the header is here, the
  // handout's state is in Lesson.
  const [headerSlot, setHeaderSlot] = useState<HTMLElement | null>(null)

  let body
  if (run && me) body = <Lesson key={run.id} run={run} me={me} polls={polls} apply={apply} headerSlot={headerSlot} />
  else if (runId !== null) body = <WaitingScreen message="Loading your lesson" />
  else if (ended) body = <WaitingScreen message="The lesson has ended" />
  else body = <WaitingScreen message="Waiting for your teacher to start the lesson" />

  return (
    <main className="learn">
      <header className="learn-head">
        <span className="learn-brand">{PRODUCT_NAME}</span>
        <span className="muted">{[className || who?.className, who?.name].filter(Boolean).join(' · ')}</span>
        <span className="learn-head-actions" ref={setHeaderSlot} />
        {run?.timer && <TimerTile timer={run.timer} serverOffsetMs={serverOffsetMs} />}
      </header>
      {offline && <p className="learn-offline" role="status">Connection lost. Trying again.</p>}
      {body}
    </main>
  )
}

function Lesson({ run, me, polls, apply, headerSlot }: {
  run: RunSnapshot
  me: MemberSnapshot
  polls: number
  apply(partial: Partial<StudentState>): void
  headerSlot: HTMLElement | null
}) {
  // A finished step the student chose to look at again, instead of where they are.
  const [lookBack, setLookBackRaw] = useState<number | null>(null)
  // Set by the student's own action, so the view that results takes focus; a view the teacher
  // changes is announced but never takes focus (that would be disorienting).
  const ownMove = useRef(false)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const setLookBack = (n: number | null) => { ownMove.current = true; setLookBackRaw(n) }
  usePreloadSlides(run)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const sent = useRef(new Set<number>())
  // The handout, held once for the whole lesson: the slides view and the Notes panel share it, and
  // it outlives every step change.
  const handout = useHandout(run)
  const [notesOpen, setNotesOpen] = useState(false)
  const notesButton = useRef<HTMLButtonElement>(null)
  const notesId = useId()

  const stretch = run.stretch
  // What the class is doing: the stretch's bounds when one is open, else the teacher's step.
  // When that changes under a student, a look-back and a stale error go: the student is brought
  // to the new view. A slide change within the same step does not count.
  const classView = stretch ? `stretch ${stretch.first}-${stretch.last}` : `step ${run.current_step}`
  const [seenView, setSeenView] = useState(classView)
  if (seenView !== classView) {
    setSeenView(classView)
    setLookBackRaw(null) // not `setLookBack`: a view the teacher changes never takes focus
    setError(null)
  }
  const position = viewPosition(run, me)
  const looking = lookBack !== null && accessOf(run, lookBack) !== 'locked' ? lookBack : null
  const atDone = stretch !== null && position === stretch.last + 1 && looking === null
  const shown = atDone ? null : (looking ?? position)
  const step = shown === null ? undefined : run.steps[shown]
  // A slides step shows the handout itself; any other screen (an interactive, the Done screen)
  // offers it from the Notes button, since blanks may be filled in at any time.
  const slidesStep = step?.type === 'slides'
  const notesHere = run.handout !== null && !slidesStep
  if (notesOpen && !notesHere) setNotesOpen(false)
  const notesShown = notesOpen && notesHere

  // Mark a step opened the first time it is on screen. A 409 (the lesson just ended) is
  // nothing to act on; a failure that never reached the server may be retried.
  const stepId = step?.id
  const alreadyOpen = stepId !== undefined && me.opened.includes(stepId)
  // `polls` is a dependency so a failed post is tried again on the next poll, once per poll.
  useEffect(() => {
    if (stepId === undefined || alreadyOpen || sent.current.has(stepId)) return
    sent.current.add(stepId)
    api.student.opened(stepId).catch((e: unknown) => {
      if (!(e instanceof ApiError && e.status === 409)) sent.current.delete(stepId)
    })
  }, [stepId, alreadyOpen, polls])

  const viewKey = atDone ? 'done' : `${shown}`
  const announcement = atDone ? 'Done. Wait for the class.' : (step?.title ?? '')
  useEffect(() => {
    if (ownMove.current) headingRef.current?.focus()
    ownMove.current = false
  }, [viewKey])

  async function go(to: number) {
    setBusy(true)
    setError(null)
    try {
      const res = await api.student.move(to)
      ownMove.current = true
      apply({ me: res.me })
      setLookBackRaw(null)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not reach your teacher. Try again.')
    } finally {
      setBusy(false)
    }
  }

  const stretchSteps = stretch
    ? run.steps.flatMap((s, i) => (i >= stretch.first && i <= stretch.last ? [{ step: s, position: i }] : []))
    : []

  let main
  if (atDone) {
    main = (
      <DoneScreen steps={stretchSteps} busy={busy} headingRef={headingRef} onReview={setLookBack}
        onBack={() => void go(stretch!.last)} />
    )
  } else if (!step) {
    main = <p className="muted">This step is not available.</p>
  } else {
    // Looking back is read-only, even at a step that is still open (the Done screen's review).
    const access = looking !== null ? 'review' : accessOf(run, shown!)
    const View = isStepType(step.type) ? MODULES[step.type].StudentView : null
    main = (
      <section className="learn-step">
        <h2 ref={headingRef} tabIndex={-1}>{step.title}</h2>
        {/* Keyed by step so each step's view starts afresh, except that consecutive slides steps
            share one view: the handout inside keeps the blank being typed in, and its place. */}
        {View
          ? <View key={slidesStep ? 'slides' : step.id} step={step} run={run}
              following={stretch === null && looking === null} access={access} />
          : <p className="muted">This kind of step is not supported on this device.</p>}
        <div className="learn-controls">
          {looking !== null ? (
            <button type="button" className="btn btn-primary" onClick={() => setLookBack(null)}>
              Back to the lesson
            </button>
          ) : stretch && (
            <>
              <button type="button" className="btn" disabled={busy || position <= stretch.first}
                onClick={() => void go(position - 1)}>
                Back
              </button>
              <button type="button" className="btn btn-primary" disabled={busy}
                onClick={() => void go(position + 1)}>
                Next
              </button>
            </>
          )}
        </div>
      </section>
    )
  }

  const notesToggle = notesHere && headerSlot && createPortal(
    <button type="button" ref={notesButton} className="btn btn-small" aria-expanded={notesShown}
      aria-controls={notesShown ? notesId : undefined} onClick={() => setNotesOpen((v) => !v)}>
      Notes
    </button>,
    headerSlot,
  )

  return (
    <HandoutContext.Provider value={handout}>
      {notesToggle}
      <div className={notesShown ? 'learn-body learn-with-notes' : 'learn-body'}>
        <div className="learn-main">
          <StepBar run={run} shown={shown} disabled={busy} onReview={setLookBack}
            onOpen={(i) => { if (i === position) { if (looking !== null) setLookBack(null) } else void go(i) }} />
          <p className="sr-only" aria-live="polite">{announcement}</p>
          {error && <p className="error" role="alert">{error}</p>}
          {main}
        </div>
        {notesShown && (
          <NotesPanel id={notesId} onClose={() => { setNotesOpen(false); notesButton.current?.focus() }} />
        )}
      </div>
    </HandoutContext.Provider>
  )
}
