import InteractiveFrame from '../../components/InteractiveFrame'
import type { StudentViewProps } from '../types'
import { readInteractiveSettings } from './settings'

/** The teacher's uploaded page, filling the step. Its calls are kept only while the step is open
 *  in a live lesson; looking back, it loads what the student saved but keeps nothing new. */
export default function StudentView({ step, run, access }: StudentViewProps) {
  const { file, name } = readInteractiveSettings(step.settings)
  if (!file) return <p className="muted">This interactive is not available.</p>
  const mode = access === 'open' && run.status === 'live' ? 'live' : 'review'
  return (
    <div className="interactive-view">
      <InteractiveFrame file={file} title={step.title || name || 'Interactive'} mode={mode} stepId={step.id} />
    </div>
  )
}
