import type { ComponentType, FC } from 'react'
import type { DashboardCell, DashboardStep, DeckView, RunSnapshot, Step } from '../lib/types'

/** Every step type the front end knows. The backend's `GET /lessons/{lid}` lists the same
 *  set in `module_types`; `registry.test.ts` fails if one has no entry here. */
export type StepType = 'slides' | 'interactive'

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
  /** The lesson being edited, for a module that uploads a file to it. */
  lessonId: number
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
  /** May be lazy (`React.lazy`), so the editor's code stays out of the students' download: it is
   *  rendered inside a `Suspense`. */
  SettingsEditor: ComponentType<SettingsEditorProps>
  ProjectorView: FC<ProjectorViewProps>
  /** Settings for a step just added, given the deck (null before one is uploaded). */
  defaultSettings(deck: DeckView | null): unknown
  /** The step's live summary on the dashboard (`summary` from the server's module), in words;
   *  '' for a shape it does not know. */
  summaryText(summary: Record<string, unknown>): string
  /** A student's dashboard cell for the step. Without one, the cell is the status in words. */
  Cell?: FC<{ cell: DashboardCell }>
  /** The step's detail panel on the teacher's dashboard (a "Details" button in its column's
   *  header opens it). It fetches and polls its own figures. Without one, there is no button. */
  DetailPanel?: FC<{ runId: number; step: DashboardStep }>
}
