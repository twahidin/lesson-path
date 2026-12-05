import SlidesSettingsEditor from './slides/SettingsEditor'
import { defaultSlidesSettings } from './slides/settings'
import SlidesStudentView from './slides/StudentView'
import type { ModuleUI, ProjectorViewProps, StepType } from './types'

// Placeholder: Task 13 replaces this with the slide projector view.
function SlidesProjectorView({ step }: ProjectorViewProps) {
  return <h2>{step.title}</h2>
}

export const MODULES: Record<StepType, ModuleUI> = {
  slides: {
    label: 'Slides',
    StudentView: SlidesStudentView,
    SettingsEditor: SlidesSettingsEditor,
    ProjectorView: SlidesProjectorView,
    defaultSettings: defaultSlidesSettings,
  },
}

export const isStepType = (t: string): t is StepType => Object.hasOwn(MODULES, t)
