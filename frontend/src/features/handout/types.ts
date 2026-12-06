/** Shapes of a handout as the server sends it (`backend/app/services/handouts.py`). */

/** One inline piece of a block: a stretch of text, a blank (by its blank id) or a line break. */
export type HRun =
  | { id: number; text: string; b?: boolean; i?: boolean; code?: boolean }
  | { blank: number }
  | { br: true }

export type HBlock =
  | { t: 'p' | 'h' | 'code'; runs: HRun[] }
  | { t: 'li'; ordered: boolean; level: number; runs: HRun[] }
  | { t: 'table'; rows: HRun[][][] }
  | { t: 'img'; src: string; alt: string }

export interface HandoutSection {
  id: number
  position: number
  heading: string
  /** 1-based deck slide numbers this section is tied to. */
  slides: number[]
  blocks: HBlock[]
}

export interface HandoutBlank {
  id: number
  section_id: number
  number: number
  answers: string[]
  match_case: boolean
  code: boolean
  /** How many students' answers this blank holds, across every run. */
  answered: number
}

/** `GET /api/teacher/lessons/{lid}/handout`, and what every handout write answers. */
export interface TeacherHandout {
  version: number
  filename: string
  report: string[]
  sections: HandoutSection[]
  blanks: HandoutBlank[]
}

/** `LessonDetail.handout`: the counts the lesson editor's panel shows. */
export interface HandoutSummary {
  version: number
  sections: number
  blanks: number
}
