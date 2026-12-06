import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, BASE } from '../../lib/api'
import type { DeckSlide } from '../../lib/types'
import HandoutBlocks from '../handout/HandoutBlocks'
import { handoutError } from '../handout/messages'
import type { HandoutBlank, HandoutSection, HBlock, HRun, TeacherHandout } from '../handout/types'
import '../../styles/console.css'
import BlankEditor from './BlankEditor'

/** A selection inside one text run: what "Make a blank" would send. Offsets are code points. */
interface Pick { sectionId: number; runId: number; start: number; end: number; text: string }

/** Every run of a block, a table's cells included. */
const blockRuns = (b: HBlock): HRun[] => (b.t === 'table' ? b.rows.flat(2) : 'runs' in b ? b.runs : [])

const codePoints = (s: string) => Array.from(s).length

/** The selection as a pick, or null unless it covers part of one text run of one section. */
function readPick(root: HTMLElement | null, data: TeacherHandout | null): Pick | null {
  const sel = window.getSelection()
  if (!root || !data || !sel || sel.rangeCount === 0 || sel.isCollapsed) return null
  const range = sel.getRangeAt(0)
  const node = range.startContainer
  if (node !== range.endContainer || node.nodeType !== Node.TEXT_NODE || !root.contains(node)) return null
  const span = node.parentElement?.closest<HTMLElement>('[data-run]')
  const section = span?.closest<HTMLElement>('[data-section]')
  if (!span || !section) return null
  const runId = Number(span.dataset.run)
  const sectionId = Number(section.dataset.section)
  const text = (node as Text).data
  // The run's text is what the server holds; a node that differs from it is not safe to measure.
  const run = data.sections.find((s) => s.id === sectionId)?.blocks.flatMap(blockRuns)
    .find((r) => 'id' in r && r.id === runId)
  if (!run || !('text' in run) || run.text !== text) return null
  // Selection offsets count UTF-16 units; the server counts code points.
  const start = codePoints(text.slice(0, range.startOffset))
  const end = codePoints(text.slice(0, range.endOffset))
  return { sectionId, runId, start, end, text: text.slice(range.startOffset, range.endOffset) }
}

/** The handout as the teacher reviews it: what the conversion found, the slides each section goes
 *  with, and every blank. Not a text editor: typos, tables and code are fixed in Word and the file
 *  uploaded again. */
export default function HandoutReview() {
  const lid = Number(useParams().lid)
  const [data, setData] = useState<TeacherHandout | null>(null)
  const [slides, setSlides] = useState<DeckSlide[]>([])
  const [loadError, setLoadError] = useState<string | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<{ where: string; message: string } | null>(null)
  const [pick, setPick] = useState<Pick | null>(null)
  const [inputKey, setInputKey] = useState(0)
  const root = useRef<HTMLDivElement>(null)
  const dataRef = useRef<TeacherHandout | null>(null)
  const barPressed = useRef(false)
  const pressTimer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const alive = useRef(true)

  useEffect(() => {
    alive.current = true
    Promise.all([api.teacher.lessons.handout(lid), api.teacher.lessons.get(lid)])
      .then(([h, lesson]) => {
        if (!alive.current) return
        setData(h)
        setSlides(lesson.deck?.slides ?? [])
      })
      .catch((e) => { if (alive.current) setLoadError(handoutError(e, "Couldn't load the handout. Reload to try again.")) })
    return () => { alive.current = false; clearTimeout(pressTimer.current) }
  }, [lid])
  useEffect(() => { dataRef.current = data }, [data])

  // The selection is the browser's, so the offer to make a blank follows its selectionchange.
  // Pressing the offer's own button can clear the selection on a touch screen before the click
  // lands; barPressed holds the offer until then.
  useEffect(() => {
    const onChange = () => {
      if (barPressed.current) return
      setPick(readPick(root.current, dataRef.current))
    }
    document.addEventListener('selectionchange', onChange)
    return () => document.removeEventListener('selectionchange', onChange)
  }, [])

  /** Runs one write; every answer is the whole handout, which replaces what is shown. */
  const write = useCallback(async (where: string, fn: () => Promise<TeacherHandout>, after?: () => void) => {
    setBusy(true)
    setErr(null)
    try {
      const next = await fn()
      if (!alive.current) return
      setData(next)
      after?.()
    } catch (e) {
      if (alive.current) setErr({ where, message: handoutError(e, "Couldn't save that. Try again.") })
    }
    if (alive.current) setBusy(false)
  }, [])

  if (loadError) return <p role="alert" className="error">{loadError}</p>
  if (!data) return <p className="muted">Loading…</p>

  const blankById = new Map<number, HandoutBlank>(data.blanks.map((b) => [b.id, b]))
  const opened = open === null ? null : blankById.get(open) ?? null
  const errorAt = (where: string) =>
    err?.where === where ? <p role="alert" className="error">{err.message}</p> : null

  function toggle(section: HandoutSection, position: number) {
    const next = section.slides.includes(position)
      ? section.slides.filter((p) => p !== position)
      : [...section.slides, position].sort((a, b) => a - b)
    void write(`s${section.id}`, () => api.teacher.lessons.setSlides(lid, section.id, next))
  }

  function renderBlank(id: number): ReactNode {
    const b = blankById.get(id)
    if (!b) return null
    const label = b.answers.length > 0 ? b.answers.join(' / ') : 'no answer yet'
    return (
      <button
        type="button"
        className={`hr-blank${b.answers.length === 0 ? ' hr-blank-empty' : ''}`}
        aria-label={`Blank ${b.number}: ${label}`}
        aria-expanded={open === b.id}
        onClick={() => { setErr(null); setOpen(open === b.id ? null : b.id) }}
      >
        {b.number}
        {b.answers.length > 0 && <span aria-hidden="true">: {b.answers[0]}</span>}
      </button>
    )
  }

  function makeBlank(p: Pick, sectionId: number) {
    void write(`s${sectionId}`,
      () => api.teacher.lessons.makeBlank(lid, {
        section_id: p.sectionId, run_id: p.runId, start: p.start, end: p.end,
      }),
      () => { window.getSelection()?.removeAllRanges(); setPick(null) })
  }

  return (
    <div ref={root}>
      <div className="page-head">
        <h1>Review the handout</h1>
        <Link to={`/teacher/lessons/${lid}`}>Back to the lesson</Link>
      </div>
      <section className="card" aria-labelledby="hr-file">
        <h2 id="hr-file" className="card-title">{data.filename}</h2>
        {data.report.length > 0 && (
          <ul className="hr-report">{data.report.map((line, i) => <li key={i}>{line}</li>)}</ul>
        )}
        <div className="row">
          <label className="btn">
            Upload a new version
            <input
              key={inputKey}
              className="visually-hidden"
              type="file"
              accept=".docx"
              disabled={busy}
              onChange={(e) => {
                const file = e.target.files?.[0]
                setInputKey((k) => k + 1)
                if (file) void write('file', () => api.teacher.lessons.uploadHandout(lid, file), () => setOpen(null))
              }}
            />
          </label>
          <p className="muted basis-full">
            To fix a typo, a table or code, change it in Word and upload the file again. Blanks and slides carry over.
          </p>
        </div>
        {errorAt('file')}
      </section>
      {data.sections.map((section) => (
        <section key={section.id} className="card hr-section" data-section={section.id} aria-labelledby={`hr-s${section.id}`}>
          <h2 id={`hr-s${section.id}`} className="card-title">{section.heading || `Section ${section.position}`}</h2>
          {slides.length > 0
            ? (
              <ul className="hr-slides" aria-label="Slides for this section">
                {slides.map((s) => {
                  const on = section.slides.includes(s.position)
                  return (
                    <li key={s.position}>
                      <button
                        type="button"
                        className="hr-slide"
                        aria-pressed={on}
                        aria-label={`Slide ${s.position} for ${section.heading || `Section ${section.position}`}`}
                        disabled={busy}
                        onClick={() => toggle(section, s.position)}
                      >
                        <img src={`${BASE}${s.thumb}`} alt="" />
                        <span className="hr-slide-num">{s.position}</span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            )
            : <p className="muted">Upload the slides to tie this section to some.</p>}
          {errorAt(`s${section.id}`)}
          <HandoutBlocks blocks={section.blocks} renderBlank={renderBlank} markRuns />
          {opened && opened.section_id === section.id && (
            <BlankEditor
              key={opened.id}
              blank={opened}
              busy={busy}
              error={err?.where === 'blank' ? err.message : null}
              onSave={(answers, matchCase) =>
                void write('blank', () => api.teacher.lessons.editBlank(lid, opened.id, { answers, match_case: matchCase }),
                  () => setOpen(null))}
              onUnblank={() =>
                void write('blank', () => api.teacher.lessons.unblank(lid, opened.id), () => setOpen(null))}
              onClose={() => setOpen(null)}
            />
          )}
        </section>
      ))}
      {pick && (
        <div
          className="hr-pick"
          onMouseDown={(e) => e.preventDefault()}
          onPointerDown={() => {
            barPressed.current = true
            clearTimeout(pressTimer.current)
            pressTimer.current = setTimeout(() => { barPressed.current = false }, 600)
          }}
        >
          <q>{pick.text}</q>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={() => { barPressed.current = false; makeBlank(pick, pick.sectionId) }}
          >
            Make a blank
          </button>
        </div>
      )}
    </div>
  )
}
