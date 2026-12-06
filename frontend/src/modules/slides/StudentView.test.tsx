import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { HandoutContext } from '../../features/handout/HandoutContext'
import type { HandoutState } from '../../features/handout/useHandout'
import { BASE } from '../../lib/api'
import type { RunSnapshot, Step } from '../../lib/types'
import { studentHandout } from '../../test/fixtures'
import StudentView from './StudentView'

const slides = [1, 2, 3, 4, 5].map((n) => ({ image: `/api/files/img${n}`, thumb: `/api/files/t${n}` }))
const step: Step = { id: 11, position: 1, type: 'slides', title: 'Photosynthesis', settings: { first: 2, last: 4 } }
const run = (over: Partial<RunSnapshot> = {}): RunSnapshot => ({
  id: 1, rev: 0, status: 'live', title: 'L', current_step: 0, current_slide: 3, stretch: null,
  timer: null, steps: [step], slides, handout: null, answers_released: false, ...over,
})

const src = () => (screen.getByRole('img') as HTMLImageElement).getAttribute('src')

describe('slides StudentView', () => {
  it('following: shows the teacher\'s slide, with no paging', () => {
    render(<StudentView step={step} run={run()} following access="open" />)
    expect(src()).toBe(`${BASE}/api/files/img4`)
    expect(screen.getByRole('img')).toHaveAttribute('alt', 'Slide 4')
    expect(screen.queryByRole('button', { name: /slide/i })).toBeNull()
  })

  it('not following: starts at the step\'s first slide and pages its own range with arrow buttons', async () => {
    const user = userEvent.setup()
    render(<StudentView step={step} run={run({ stretch: { first: 0, last: 0 } })} following={false} access="open" />)
    expect(src()).toBe(`${BASE}/api/files/img2`)
    expect(screen.getByRole('img')).toHaveAttribute('alt', 'Slide 2')
    expect(screen.getByRole('button', { name: 'Previous slide' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Next slide' }))
    await user.click(screen.getByRole('button', { name: 'Next slide' }))
    expect(src()).toBe(`${BASE}/api/files/img4`)
    expect(screen.getByRole('button', { name: 'Next slide' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Previous slide' }))
    expect(screen.getByRole('img')).toHaveAttribute('alt', 'Slide 3')
  })

  it('review is paged the same way', () => {
    render(<StudentView step={step} run={run()} following={false} access="review" />)
    expect(src()).toBe(`${BASE}/api/files/img2`)
  })

  it('the slide the teacher moves to does not move a student who is paging on their own', async () => {
    const view = render(<StudentView step={step} run={run({ stretch: { first: 0, last: 0 } })} following={false} access="open" />)
    view.rerender(<StudentView step={step} run={run({ stretch: { first: 0, last: 0 }, current_slide: 0 })} following={false} access="open" />)
    expect(src()).toBe(`${BASE}/api/files/img2`)
  })
})

it('a new step resets the page without a remount: the parent keeps one slides view across steps', async () => {
  const user = userEvent.setup()
  const paged = run({ stretch: { first: 0, last: 1 } })
  const view = render(<StudentView step={step} run={paged} following={false} access="open" />)
  await user.click(screen.getByRole('button', { name: 'Next slide' }))
  await user.click(screen.getByRole('button', { name: 'Next slide' }))
  expect(src()).toBe(`${BASE}/api/files/img4`)
  // slide 4 is in the next step's range too; the next step still starts at its own first slide
  const next: Step = { id: 12, position: 2, type: 'slides', title: 'More', settings: { first: 3, last: 5 } }
  view.rerender(<StudentView step={next} run={paged} following={false} access="open" />)
  expect(src()).toBe(`${BASE}/api/files/img3`)
})

describe('slides StudentView with a handout', () => {
  const handoutState = (over: Partial<HandoutState> = {}): HandoutState => ({
    data: studentHandout, values: { 30: 'for' }, setValue: vi.fn(), status: 'saved', locked: false, ...over,
  })
  const withNotes = (ui: ReactNode, state: HandoutState | null = handoutState()) =>
    render(<HandoutContext.Provider value={state}>{ui}</HandoutContext.Provider>)
  const withHandout = (over: Partial<RunSnapshot> = {}) => run({ handout: { version: 1 }, ...over })

  it('shows the notes and a "Show slide" toggle that shows the current slide', async () => {
    const user = userEvent.setup()
    withNotes(<StudentView step={step} run={withHandout()} following access="open" />)
    expect(screen.getByRole('textbox', { name: 'Blank 1' })).toHaveValue('for')
    expect(screen.queryByRole('img')).toBeNull()
    const toggle = screen.getByRole('button', { name: 'Show slide' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(src()).toBe(`${BASE}/api/files/img4`)
    expect(screen.getByRole('textbox', { name: 'Blank 1' })).toBeInTheDocument()
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('without a handout, shows the slide image and no notes', () => {
    withNotes(<StudentView step={step} run={run()} following access="open" />)
    expect(src()).toBe(`${BASE}/api/files/img4`)
    expect(screen.queryByRole('button', { name: 'Show slide' })).toBeNull()
    expect(screen.queryByRole('textbox')).toBeNull()
  })

  it('following: the section for the teacher\'s slide is current', () => {
    withNotes(<StudentView step={step} run={withHandout({ current_slide: 3 })} following access="open" />)
    expect(screen.getByRole('heading', { name: 'Functions' }).closest('section')).toHaveAttribute('aria-current', 'true')
    expect(screen.getByRole('heading', { name: 'Loops' }).closest('section')).not.toHaveAttribute('aria-current')
  })

  it('paging on their own: the section for the slide the student shows is current', async () => {
    const user = userEvent.setup()
    // the teacher is on slide 4, the student pages the step's own range from slide 2
    withNotes(<StudentView step={step} run={withHandout({ stretch: { first: 0, last: 0 } })} following={false} access="open" />)
    const loops = () => screen.getByRole('heading', { name: 'Loops' }).closest('section')
    const functions = () => screen.getByRole('heading', { name: 'Functions' }).closest('section')
    expect(loops()).toHaveAttribute('aria-current', 'true')
    await user.click(screen.getByRole('button', { name: 'Next slide' }))
    await user.click(screen.getByRole('button', { name: 'Next slide' }))
    expect(functions()).toHaveAttribute('aria-current', 'true')
    expect(loops()).not.toHaveAttribute('aria-current')
  })

  it('says the notes are on their way while they load', () => {
    withNotes(<StudentView step={step} run={withHandout()} following access="open" />, handoutState({ data: null }))
    expect(screen.getByText('Loading your notes')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Show slide' })).toBeInTheDocument()
  })

  it('locked, the blanks are read-only', () => {
    withNotes(<StudentView step={step} run={withHandout()} following access="open" />, handoutState({ locked: true }))
    expect(screen.getByRole('textbox', { name: 'Blank 1' })).toHaveAttribute('readonly')
  })

  it('shows how the saving is going', () => {
    withNotes(<StudentView step={step} run={withHandout()} following access="open" />, handoutState({ status: 'offline' }))
    expect(screen.getByText('Not saved yet. Trying again.')).toBeInTheDocument()
  })
})
