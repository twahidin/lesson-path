import { BASE } from '../../lib/api'
import type { ProjectorViewProps } from '../types'

/** The teacher's slide on the projector: scaled to fit, never cropped. */
export default function ProjectorView({ run }: ProjectorViewProps) {
  const slide = run.slides[run.current_slide]
  if (!slide) return null
  return (
    <img className="projector-img" src={`${BASE}${slide.image}`} alt={`Slide ${run.current_slide + 1}`} />
  )
}
