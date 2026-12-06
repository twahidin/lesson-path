import InteractiveFrame from '../../components/InteractiveFrame'
import type { ProjectorViewProps } from '../types'
import { readInteractiveSettings } from './settings'

/** The page on the big screen, in preview: the teacher can show it working, and nothing it does
 *  is kept. Once the page has focus, the presenter's keys and clicks go to the page. */
export default function ProjectorView({ step }: ProjectorViewProps) {
  const { file, name } = readInteractiveSettings(step.settings)
  if (!file) return null
  return (
    <div className="projector-interactive">
      <InteractiveFrame file={file} title={step.title || name || 'Interactive'} mode="preview" stepId={step.id} />
    </div>
  )
}
