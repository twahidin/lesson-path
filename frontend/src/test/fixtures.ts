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
  module_types: [{ type: 'slides', label: 'Slides' }],
}
