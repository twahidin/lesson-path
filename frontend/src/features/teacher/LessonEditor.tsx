import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useBlocker, useParams } from 'react-router-dom'
import { api, ApiError } from '../../lib/api'
import type { LessonDetail, Step } from '../../lib/types'
import { MODULES, isStepType } from '../../modules/registry'
import '../../styles/console.css'
import DeckPanel from './DeckPanel'
import HandoutPanel from './HandoutPanel'
import StartPanel from './StartPanel'
import StepsEditor, { type DraftStep } from './StepsEditor'

const POLL_MS = 2000

const toInput = ({ id, type, title, settings }: DraftStep) => ({ ...(id === undefined ? {} : { id }), type, title, settings })
const fingerprint = (steps: DraftStep[]) => JSON.stringify(steps.map(toInput))

/** One lesson: its PowerPoint and its ordered steps. Edits to the steps stay in this component
 *  until Save (no autosave); closing the tab with unsaved edits asks first, and a lesson cannot be started
 *  from steps that are not saved. */
export default function LessonEditor() {
  const lid = Number(useParams().lid)
  const [lesson, setLesson] = useState<LessonDetail | null>(null)
  const [loadError, setLoadError] = useState(false)
  const [draft, setDraft] = useState<DraftStep[]>([])
  const [saved, setSaved] = useState('[]')
  const [problems, setProblems] = useState<string[]>([])
  const [stepError, setStepError] = useState<{ index: number; message: string } | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [saveStatus, setSaveStatus] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [deckError, setDeckError] = useState<string | null>(null)
  const alive = useRef(true)
  const keys = useRef(0)

  const adopt = useCallback((steps: Step[]): DraftStep[] => steps.map((s) => ({
    key: (keys.current += 1), id: s.id, type: s.type, title: s.title, settings: s.settings,
  })), [])

  const load = useCallback(async () => {
    const d = await api.teacher.lessons.get(lid)
    if (!alive.current) return
    const steps = adopt(d.steps)
    setLesson(d)
    setProblems(d.problems)
    setDraft(steps)
    setSaved(fingerprint(steps))
  }, [lid, adopt])

  useEffect(() => {
    alive.current = true
    load().catch(() => { if (alive.current) setLoadError(true) })
    return () => { alive.current = false }
  }, [load])

  // Only the deck changes while converting; the steps being edited are never replaced.
  const converting = lesson?.deck?.status === 'converting'
  // A chained timeout, not an interval: the next poll is scheduled only after the last one
  // settles, so a slow answer never stacks requests or lets a stale one overwrite a newer.
  useEffect(() => {
    if (!converting) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const schedule = () => {
      timer = setTimeout(async () => {
        let again = true
        try {
          const d = await api.teacher.lessons.get(lid)
          if (stopped || !alive.current) return
          setLesson((cur) => (cur ? { ...cur, deck: d.deck } : cur))
          again = d.deck?.status === 'converting'
        } catch { /* the next tick tries again */ }
        if (again && !stopped) schedule()
      }, POLL_MS)
    }
    schedule()
    return () => { stopped = true; clearTimeout(timer) }
  }, [converting, lid])

  const dirty = fingerprint(draft) !== saved
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  // Leaving this page with unsaved steps (a link, Back) asks first; the beforeunload warning
  // above covers closing the tab.
  const blocker = useBlocker(dirty)

  async function upload(file: File) {
    setUploading(true)
    setDeckError(null)
    try {
      await api.teacher.lessons.uploadDeck(lid, file)
    } catch (err) {
      if (alive.current) {
        setDeckError(err instanceof ApiError && typeof err.detail === 'string'
          ? err.detail : "Couldn't upload the file. Try again.")
        setUploading(false)
      }
      return
    }
    if (!alive.current) return
    // The upload was accepted: refresh only the deck, so unsaved step edits survive.
    try {
      const d = await api.teacher.lessons.get(lid)
      if (alive.current) setLesson((cur) => (cur ? { ...cur, deck: d.deck } : cur))
    } catch {
      if (alive.current) setDeckError("Uploaded, but the page couldn't refresh. Reload the page.")
    }
    if (alive.current) setUploading(false)
  }

  function edit(next: DraftStep[]) {
    setDraft(next)
    setStepError(null)
    setSaveError(null)
    setSaveStatus(null)
  }

  function add(type: string) {
    if (!isStepType(type)) return
    edit([...draft, {
      key: (keys.current += 1), type, title: '', settings: MODULES[type].defaultSettings(lesson?.deck ?? null),
    }])
  }

  async function save() {
    setSaving(true)
    setStepError(null)
    setSaveError(null)
    setSaveStatus(null)
    try {
      const res = await api.teacher.lessons.putSteps(lid, draft.map(toInput))
      if (!alive.current) return
      const steps = adopt(res.steps)
      setDraft(steps)
      setSaved(fingerprint(steps))
      setProblems(res.problems)
      setSaveStatus('Saved.')
    } catch (err) {
      if (!alive.current) return
      const d = err instanceof ApiError ? err.detail : null
      if (err instanceof ApiError && err.status === 422 && d !== null && typeof d === 'object' && 'step' in d && 'message' in d) {
        setStepError({ index: Number(d.step), message: String(d.message) })
      } else if (err instanceof ApiError && (err.status === 409 || err.status === 422) && typeof d === 'string') {
        setSaveError(d) // the server's own reason, such as "End the live lesson before changing its steps"
      } else {
        setSaveError("Couldn't save the steps. Try again.")
      }
    }
    if (alive.current) setSaving(false)
  }

  if (loadError) return <p role="alert" className="error">Couldn't load this lesson. Reload to try again.</p>
  if (!lesson) return <p className="muted">Loading…</p>

  return (
    <>
      <div className="page-head">
        <h1>{lesson.title}</h1>
        <Link to="/teacher/lessons">Lessons</Link>
      </div>
      {blocker.state === 'blocked' && (
        <div className="modal-backdrop">
          <div className="modal" role="dialog" aria-modal="true" aria-labelledby="leave-title">
            <p id="leave-title">You have unsaved changes to the steps. Leave without saving?</p>
            <div className="modal-actions">
              <button type="button" className="btn btn-primary" autoFocus onClick={() => blocker.reset()}>
                Stay
              </button>
              <button type="button" className="btn" onClick={() => blocker.proceed()}>Leave</button>
            </div>
          </div>
        </div>
      )}
      <StartPanel lessonId={lid} unsaved={dirty} />
      <DeckPanel deck={lesson.deck} busy={uploading} error={deckError} onUpload={upload} />
      <HandoutPanel
        lessonId={lid}
        handout={lesson.handout}
        onChange={(handout) => setLesson((cur) => (cur ? { ...cur, handout } : cur))}
      />
      <StepsEditor
        lessonId={lid}
        steps={draft}
        deck={lesson.deck}
        problems={problems}
        moduleTypes={lesson.module_types}
        stepError={stepError}
        dirty={dirty}
        saving={saving}
        status={saveStatus}
        error={saveError}
        onChange={edit}
        onAdd={add}
        onSave={save}
      />
    </>
  )
}
