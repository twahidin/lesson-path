import type { StudentHandoutData, TeacherHandout } from '../features/handout/types'
import type { LessonDetail } from '../lib/types'

export const slide = (position: number, notes = '') => ({
  position,
  image: `/api/files/img${position}`,
  thumb: `/api/files/thumb${position}`,
  notes,
})

/** A lesson with a ready three-slide deck and one slides step. */
export const lessonDetail: LessonDetail = {
  id: 7,
  title: 'Photosynthesis',
  deck: {
    status: 'ready',
    error: null,
    slide_count: 3,
    slides: [slide(1, 'Say hello'), slide(2, 'Define the word'), slide(3)],
  },
  steps: [{ id: 11, position: 1, type: 'slides', title: 'Intro', settings: { first: 1, last: 2 } }],
  problems: [],
  // Every type the backend registers (`backend/app/modules/__init__.py`), as it lists them.
  module_types: [{ type: 'slides', label: 'Slides' }, { type: 'interactive', label: 'Interactive' }],
  handout: null,
}

/** A handout of two sections: blank 3 (id 30) sits in section 5, with one run of "😀 for loop". */
export const handoutView: TeacherHandout = {
  version: 1,
  filename: 'loops.docx',
  report: ['Table 2 was kept as a table.'],
  sections: [
    {
      id: 5, position: 1, heading: 'Loops', slides: [1],
      blocks: [
        { t: 'p', runs: [{ id: 1, text: 'Use a ' }, { blank: 30 }, { id: 2, text: ' to repeat.' }] },
        { t: 'p', runs: [{ id: 3, text: '😀 for loop' }, { id: 4, text: ' and more' }] },
      ],
    },
    {
      id: 6, position: 2, heading: 'Functions', slides: [],
      blocks: [{ t: 'p', runs: [{ id: 5, text: 'Define it.' }, { blank: 31 }] }],
    },
  ],
  blanks: [
    { id: 30, section_id: 5, number: 3, answers: ['for loop'], match_case: false, code: false, answered: 0 },
    { id: 31, section_id: 6, number: 4, answers: [], match_case: true, code: false, answered: 0 },
  ],
}

/** The handout as a student sees it (`GET /api/student/handout`): blank 30 ("Blank 1") in
 *  section Loops, tied to slides 2 and 3; blank 31 ("Blank 2", a code blank) in section
 *  Functions, tied to slide 4. Nothing typed yet, answers not released. */
export const studentHandout: StudentHandoutData = {
  version: 1,
  sections: [
    {
      id: 5, heading: 'Loops', slides: [2, 3],
      blocks: [{ t: 'p', runs: [{ id: 1, text: 'Use a ' }, { blank: 30 }, { id: 2, text: ' loop to repeat.' }] }],
    },
    {
      id: 6, heading: 'Functions', slides: [4],
      blocks: [{ t: 'p', runs: [{ id: 3, text: 'Define one with ' }, { blank: 31 }] }],
    },
  ],
  blanks: [{ id: 30, code: false }, { id: 31, code: true }],
  answers: {},
  released: false,
}
