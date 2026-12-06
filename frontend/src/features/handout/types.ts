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

/** `GET /api/student/handout`: the live run's handout as a student sees it. `blanks` are in
 *  reading order ("Blank n" is index + 1). `answers` holds the student's own saved values by blank
 *  id. `results` (every blank) comes only once the teacher has released the answers. */
export interface StudentHandoutData {
  version: number
  sections: Pick<HandoutSection, 'id' | 'heading' | 'slides' | 'blocks'>[]
  blanks: { id: number; code: boolean }[]
  answers: Record<string, string>
  released: boolean
  results?: Record<string, { correct: boolean; accepted: string[] }>
}

/** One blank as `POST /api/student/handout/answers` takes it. */
export interface AnswerItem {
  blank_id: number
  value: string
  seq: number
}

/** `GET /api/teacher/runs/{rid}/handout`: how the class did on each blank, in reading order.
 *  `top_wrong` is the commonest wrong answer and the students who wrote it. */
export interface RunNotesDetail {
  released: boolean
  blanks: {
    id: number
    number: number
    section: string
    answers: string[]
    filled: number
    correct: number
    right_pct: number
    top_wrong: { value: string; names: string[] } | null
  }[]
}
