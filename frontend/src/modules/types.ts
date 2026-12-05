import type { FC } from 'react'
import type { DeckView, RunSnapshot, Step } from '../lib/types'

/** Every step type the front end knows. The backend's `GET /lessons/{lid}` lists the same
 *  set in `module_types`; `registry.test.ts` fails if one has no entry here. */
export type StepType = 'slides'

/** What a student's device shows for a step. `access` is whether the student may move on their
 *  own ('open'), only look back ('review') or not at all ('locked'). */
export interface StudentViewProps {
  step: Step
  run: RunSnapshot
  following: boolean
  access: 'open' | 'review' | 'locked'
}

/** The step's settings form in the lesson editor. */
export interface SettingsEditorProps {
  /** The step's 1-based place in the lesson: every control's accessible name carries it. */
  stepNumber: number
  settings: unknown
  onChange(next: unknown): void
  deck: DeckView | null
}

/** What the projector (the teacher's big screen) shows for a step. */
export interface ProjectorViewProps {
  step: Step
  run: RunSnapshot
}

export interface ModuleUI {
  label: string
  StudentView: FC<StudentViewProps>
  SettingsEditor: FC<SettingsEditorProps>
  ProjectorView: FC<ProjectorViewProps>
  /** Settings for a step just added, given the deck (null before one is uploaded). */
  defaultSettings(deck: DeckView | null): unknown
}
