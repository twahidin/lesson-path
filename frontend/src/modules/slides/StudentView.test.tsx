import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { BASE } from '../../lib/api'
import type { RunSnapshot, Step } from '../../lib/types'
import StudentView from './StudentView'

const slides = [1, 2, 3, 4, 5].map((n) => ({ image: `/api/files/img${n}`, thumb: `/api/files/t${n}` }))
const step: Step = { id: 11, position: 1, type: 'slides', title: 'Photosynthesis', settings: { first: 2, last: 4 } }
const run = (over: Partial<RunSnapshot> = {}): RunSnapshot => ({
  id: 1, rev: 0, status: 'live', title: 'L', current_step: 0, current_slide: 3, stretch: null,
  timer: null, steps: [step], slides, ...over,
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
