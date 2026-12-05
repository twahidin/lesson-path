import { useState } from 'react'
import { BASE } from '../../lib/api'
import type { StudentViewProps } from '../types'
import { readSlidesSettings } from './settings'

/** One slide, full size. Following, it is the teacher's slide. Otherwise the student pages the
 *  step's own range on their own device: the page is local state (not sent to the server), it
 *  starts at the step's first slide, and the parent keys this view by step so a new step resets it. */
export default function StudentView({ step, run, following }: StudentViewProps) {
  const { first, last } = readSlidesSettings(step.settings)
  const lo = Math.max(0, first - 1)
  const hi = Math.min(run.slides.length - 1, Math.max(lo, last - 1))
  const [page, setPage] = useState(lo)

  const index = following ? run.current_slide : Math.min(Math.max(page, lo), hi)
  const slide = run.slides[index]
  if (!slide) return <p className="muted">This slide is not available.</p>

  return (
    <div className="slide-view">
      <img className="slide-img" src={`${BASE}${slide.image}`} alt={`Slide ${index + 1}`} />
      {!following && (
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
      )}
    </div>
  )
}
