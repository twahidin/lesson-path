import { lazy } from 'react'
import InteractiveCell from './interactive/Cell'
import InteractiveDetailPanel from './interactive/DetailPanel'
import InteractiveProjectorView from './interactive/ProjectorView'
import { defaultInteractiveSettings, interactiveSummaryText } from './interactive/settings'
import InteractiveStudentView from './interactive/StudentView'
import SlidesProjectorView from './slides/ProjectorView'
import SlidesSettingsEditor from './slides/SettingsEditor'
import { defaultSlidesSettings, slidesSummaryText } from './slides/settings'
import SlidesStudentView from './slides/StudentView'
import type { ModuleUI, StepType } from './types'

// Lazy: the upload form, the paragraph for the AI and the starter file are the teacher's alone,
// and this registry is in every student's download.
const InteractiveSettingsEditor = lazy(() => import('./interactive/SettingsEditor'))

export const MODULES: Record<StepType, ModuleUI> = {
  slides: {
    label: 'Slides',
    StudentView: SlidesStudentView,
    SettingsEditor: SlidesSettingsEditor,
    ProjectorView: SlidesProjectorView,
    defaultSettings: defaultSlidesSettings,
    summaryText: slidesSummaryText,
  },
  interactive: {
    label: 'Interactive',
    StudentView: InteractiveStudentView,
    SettingsEditor: InteractiveSettingsEditor,
    ProjectorView: InteractiveProjectorView,
    defaultSettings: defaultInteractiveSettings,
    summaryText: interactiveSummaryText,
    Cell: InteractiveCell,
    DetailPanel: InteractiveDetailPanel,
  },
}

export const isStepType = (t: string): t is StepType => Object.hasOwn(MODULES, t)
