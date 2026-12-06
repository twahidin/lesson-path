import { useContext, useId, useState } from 'react'
import { HandoutContext } from '../../features/handout/HandoutContext'
import StudentHandout, { SaveStatusLine } from '../../features/handout/StudentHandout'
import { BASE } from '../../lib/api'
import type { StudentViewProps } from '../types'
import { readSlidesSettings } from './settings'

/** One slide, full size. Following, it is the teacher's slide. Otherwise the student pages the
 *  step's own range on their own device: the page is local state (not sent to the server) and
 *  starts at the step's first slide. The parent keeps one slides view across slides steps (so the
 *  handout inside keeps the blank being typed in), so the page is kept per step here.
 *
 *  When the lesson has a handout, the view is the handout instead, with the section for the slide
 *  on screen marked, and a "Show slide" toggle beside it. */
export default function StudentView({ step, run, following }: StudentViewProps) {
  const { first, last } = readSlidesSettings(step.settings)
  const lo = Math.max(0, first - 1)
  const hi = Math.min(run.slides.length - 1, Math.max(lo, last - 1))
  const [paged, setPaged] = useState({ step: step.id, page: lo })
  const page = paged.step === step.id ? paged.page : lo
  const setPage = (p: number) => setPaged({ step: step.id, page: p })
  const [showSlide, setShowSlide] = useState(false)
  const handout = useContext(HandoutContext)
  const slideId = useId()

  const index = following ? run.current_slide : Math.min(Math.max(page, lo), hi)
  const slide = run.slides[index]

  const pager = !following && (
    <div className="slide-pager">
      <button type="button" className="btn" disabled={index <= lo}
        onClick={() => setPage(index - 1)}>
        Previous slide
      </button>
      <span className="muted">{index - lo + 1} of {hi - lo + 1}</span>
      <button type="button" className="btn" disabled={index >= hi}
        onClick={() => setPage(index + 1)}>
        Next slide
      </button>
    </div>
  )
  const image = slide && (
    <img className="slide-img" src={`${BASE}${slide.image}`} alt={`Slide ${index + 1}`} />
  )

  if (run.handout && handout) {
    const { data } = handout
    return (
      <div className="slide-view">
        <div className="slide-notes-bar">
          <button type="button" className="btn" aria-expanded={showSlide} aria-controls={slideId}
            onClick={() => setShowSlide((v) => !v)}>
            Show slide
          </button>
          {pager}
          {data && !data.released && <SaveStatusLine status={handout.status} />}
        </div>
        <div className={showSlide ? 'slide-notes slide-shown' : 'slide-notes'}>
          <div id={slideId} className="slide-notes-slide" hidden={!showSlide}>
            {showSlide && (image || <p className="muted">This slide is not available.</p>)}
          </div>
          {data
            ? <StudentHandout data={data} values={handout.values} onChange={handout.setValue}
                currentSlide={slide ? index + 1 : null} locked={handout.locked} />
            : <p className="muted">Loading your notes</p>}
        </div>
      </div>
    )
  }

  if (!slide) return <p className="muted">This slide is not available.</p>
  return (
    <div className="slide-view">
      {image}
      {pager}
    </div>
  )
}
