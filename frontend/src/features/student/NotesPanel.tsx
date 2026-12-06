import { useContext, useEffect, useRef } from 'react'
import { HandoutContext } from '../handout/HandoutContext'
import StudentHandout, { SaveStatusLine } from '../handout/StudentHandout'

interface Props {
  id: string
  onClose(): void
}

/** The handout beside a step that is not slides (an interactive, the Done screen): the same notes,
 *  drafts and saves as the slides view, from `HandoutContext`. No section is marked: no slide is on
 *  this screen. Not modal: the step stays usable beside it. */
export default function NotesPanel({ id, onClose }: Props) {
  const handout = useContext(HandoutContext)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { heading.current?.focus() }, [])
  const data = handout?.data ?? null

  return (
    <aside id={id} className="notes-panel" role="complementary" aria-labelledby={`${id}-title`}
      onKeyDown={(e) => { if (e.key === 'Escape') onClose() }}>
      <div className="notes-panel-head">
        <h2 id={`${id}-title`} ref={heading} tabIndex={-1}>Notes</h2>
        {handout && data && !data.released && <SaveStatusLine status={handout.status} />}
        <button type="button" className="btn btn-small" aria-label="Close notes" onClick={onClose}>
          Close
        </button>
      </div>
      {handout && data
        ? <StudentHandout data={data} values={handout.values} onChange={handout.setValue}
            currentSlide={null} locked={handout.locked} />
        : <p className="muted">Loading your notes</p>}
    </aside>
  )
}
