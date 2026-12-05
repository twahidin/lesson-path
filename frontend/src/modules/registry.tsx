import SlidesSettingsEditor from './slides/SettingsEditor'
import { defaultSlidesSettings } from './slides/settings'
import type { ModuleUI, ProjectorViewProps, StepType, StudentViewProps } from './types'

// Placeholders: Tasks 12 and 13 replace these with the slide views.
function SlidesStudentView({ step }: StudentViewProps) {
  return <h2>{step.title}</h2>
}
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
