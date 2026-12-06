import { useEffect, useMemo, useRef, type ReactNode } from 'react'
import HandoutBlocks from './HandoutBlocks'
import type { StudentHandoutData } from './types'
import type { SaveStatus } from './useHandout'

/** After the student scrolls or touches the handout, following the slide leaves it alone this long. */
const QUIET_MS = 5000
/** Scroll events this soon after its own scrollIntoView are its own, not the student's. */
const OWN_SCROLL_MS = 1000

interface Props {
  data: StudentHandoutData
  values: Record<number, string>
  onChange(blankId: number, value: string): void
  /** The 1-based deck slide the student's slides view shows (the teacher's while following, their
   *  own while paging), or null on other steps. */
  currentSlide: number | null
  /** The release is seen but its handout has not landed yet (or the grace is over): the blanks
   *  show what was typed, read-only. */
  locked?: boolean
}

type Result = NonNullable<StudentHandoutData['results']>[string]

const reducedMotion = () =>
  typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** A released blank, read-only: right, wrong with the first accepted answer beside it, or empty. A
 *  blank the teacher gave no answer for gets no verdict. */
function marked(value: string, result: Result | undefined, code: boolean): ReactNode {
  const cls = code ? ' sh-code' : ''
  const answer = result?.accepted[0]
  if (!value.trim()) {
    return (
      <span className={`sh-ans sh-empty${cls}`}>
        {answer === undefined ? 'No answer' : `No answer · Answer: ${answer}`}
      </span>
    )
  }
  if (!result || answer === undefined) return <span className={`sh-ans${cls}`}>{value}</span>
  if (result.correct) {
    return (
      <span className={`sh-ans sh-right${cls}`}>
        <span>{value}</span><span className="sr-only"> Right</span>
      </span>
    )
  }
  return (
    <span className={`sh-ans sh-wrong${cls}`}>
      <s>{value}</s><span className="sr-only"> Wrong.</span> <span className="sh-fix">Answer: {answer}</span>
    </span>
  )
}

/** Width of a blank's box, in characters: room for what is typed, within reason. */
const boxSize = (value: string) => Math.min(40, Math.max(8, value.length + 2))

/** The handout as one running document. The sections tagged with the slide on screen are marked, and
 *  a change of slide scrolls the first of them into view, unless the student is typing in a blank,
 *  or scrolled or touched the handout in the last 5 s (they may be fixing an earlier blank). Before
 *  release each blank is an input; after, the handout is read-only and shows the corrections. */
export default function StudentHandout({ data, values, onChange, currentSlide, locked = false }: Props) {
  const root = useRef<HTMLDivElement>(null)
  const touchedAt = useRef(-Infinity)
  const ownScrollUntil = useRef(-Infinity)

  const blanks = useMemo(
    () => new Map(data.blanks.map((b, i) => [b.id, { n: i + 1, code: b.code }])), [data.blanks])

  useEffect(() => {
    const el = root.current
    if (!el || currentSlide === null) return
    const target = el.querySelector<HTMLElement>(':scope > section[aria-current="true"]')
    if (!target) return
    const focused = document.activeElement
    if (focused instanceof HTMLInputElement && el.contains(focused)) return
    if (Date.now() - touchedAt.current < QUIET_MS) return
    ownScrollUntil.current = Date.now() + OWN_SCROLL_MS
    // jsdom has no scrollIntoView
    target.scrollIntoView?.({ block: 'start', behavior: reducedMotion() ? 'auto' : 'smooth' })
  }, [currentSlide])

  const touched = () => { touchedAt.current = Date.now() }
  const scrolled = () => { if (Date.now() >= ownScrollUntil.current) touched() }

  // Returns elements, never a component defined here: one would remount on every render (the poll
  // renders every second) and take the focus out of the blank being typed in.
  function renderBlank(blankId: number): ReactNode {
    const blank = blanks.get(blankId)
    if (!blank) return null
    if (data.released) {
      return marked(data.answers[String(blankId)] ?? '', data.results?.[String(blankId)], blank.code)
    }
    const value = values[blankId] ?? ''
    return (
      <input type="text" className={blank.code ? 'sh-blank sh-code' : 'sh-blank'}
        aria-label={`Blank ${blank.n}`} value={value} size={boxSize(value)} readOnly={locked}
        onChange={(e) => onChange(blankId, e.target.value)}
        maxLength={200} autoCapitalize="off" autoCorrect="off" spellCheck={false} autoComplete="off" />
    )
  }

  return (
    <div className="sh" ref={root} onScroll={scrolled} onTouchStart={touched} onWheel={touched}
      onPointerDown={touched}>
      {data.released && (
        <p className="sh-released">Your teacher has released the answers. Your notes are read-only now.</p>
      )}
      {data.sections.map((s) => {
        const current = currentSlide !== null && s.slides.includes(currentSlide)
        return (
          <section key={s.id} className={current ? 'sh-section is-current' : 'sh-section'}
            aria-current={current ? 'true' : undefined}>
            {current && <p className="sh-now">Now on screen</p>}
            {s.heading && <h3 className="sh-heading">{s.heading}</h3>}
            <HandoutBlocks blocks={s.blocks} renderBlank={renderBlank} />
          </section>
        )
      })}
    </div>
  )
}

const STATUS_TEXT: Record<SaveStatus, string> = {
  saved: 'Saved',
  saving: 'Saving…',
  offline: 'Not saved yet. Trying again.',
}

/** How the saving is going, for the bar above the handout. */
export function SaveStatusLine({ status }: { status: SaveStatus }) {
  return <span className={`sh-status sh-status-${status}`}>{STATUS_TEXT[status]}</span>
}
