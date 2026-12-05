import SlidesProjectorView from './slides/ProjectorView'
import SlidesSettingsEditor from './slides/SettingsEditor'
import { defaultSlidesSettings } from './slides/settings'
import SlidesStudentView from './slides/StudentView'
import type { ModuleUI, StepType } from './types'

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
