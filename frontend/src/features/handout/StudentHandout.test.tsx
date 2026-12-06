import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import StudentHandout from './StudentHandout'
import type { StudentHandoutData } from './types'

const data: StudentHandoutData = {
  version: 1,
  sections: [
    { id: 1, heading: 'Intro', slides: [1], blocks: [{ t: 'p', runs: [{ id: 1, text: 'Welcome.' }] }] },
    {
      id: 2, heading: 'Loops', slides: [3],
      blocks: [{ t: 'p', runs: [{ id: 2, text: 'A ' }, { blank: 30 }, { id: 3, text: ' loop repeats.' }] }],
    },
    {
      id: 3, heading: 'More loops', slides: [3, 4],
      blocks: [{ t: 'p', runs: [{ id: 4, text: 'Define with ' }, { blank: 31 }, { id: 5, text: ', give back with ' }, { blank: 32 }] }],
    },
  ],
  blanks: [{ id: 30, code: false }, { id: 31, code: true }, { id: 32, code: false }],
  answers: {},
  released: false,
}

const released: StudentHandoutData = {
  ...data,
  answers: { 30: 'while', 31: 'def' },
  released: true,
  results: {
    30: { correct: false, accepted: ['for', 'for loop'] },
    31: { correct: true, accepted: ['def'] },
    32: { correct: false, accepted: ['return'] },
  },
}

type Props = Parameters<typeof StudentHandout>[0]

function view(props: Partial<Props> = {}) {
  const onChange = vi.fn()
  let current: Props = { data, values: {}, onChange, currentSlide: 1, ...props }
  const r = render(<StudentHandout {...current} />)
  const update = (next: Partial<Props>) => {
    current = { ...current, ...next }
    r.rerender(<StudentHandout {...current} />)
  }
  const root = r.container.querySelector('.sh') as HTMLElement
  return { ...r, onChange, update, root }
}

const section = (heading: string) => screen.getByRole('heading', { name: heading }).closest('section')!

// jsdom has no scrollIntoView; record which element each call was made on.
const scrolled = vi.fn()
beforeEach(() => {
  Element.prototype.scrollIntoView = scrolled
  scrolled.mockClear()
})
afterEach(() => {
  Reflect.deleteProperty(Element.prototype, 'scrollIntoView')
  vi.useRealTimers()
})

describe('StudentHandout: following the slide', () => {
  it('marks the sections tagged with the slide, and a slide change scrolls the first of them into view', () => {
    const { update } = view({ currentSlide: 1 })
    expect(section('Intro')).toHaveAttribute('aria-current', 'true')
    expect(section('Intro')).toHaveClass('is-current')
    expect(section('Loops')).not.toHaveAttribute('aria-current')
    expect(scrolled.mock.contexts).toEqual([section('Intro')])

    scrolled.mockClear()
    update({ currentSlide: 3 })
    expect(section('Loops')).toHaveAttribute('aria-current', 'true')
    expect(section('Loops')).toHaveClass('is-current')
    expect(section('More loops')).toHaveAttribute('aria-current', 'true')
    expect(section('Intro')).not.toHaveAttribute('aria-current')
    expect(section('Intro')).not.toHaveClass('is-current')
    expect(scrolled.mock.contexts).toEqual([section('Loops')])
  })

  it('a slide no section is tagged with, or none at all, marks nothing and scrolls nowhere', () => {
    const { update } = view({ currentSlide: 1 })
    scrolled.mockClear()
    update({ currentSlide: 9 })
    expect(document.querySelectorAll('[aria-current]')).toHaveLength(0)
    update({ currentSlide: null })
    expect(document.querySelectorAll('[aria-current]')).toHaveLength(0)
    expect(scrolled).not.toHaveBeenCalled()
  })

  it('does not scroll while an input in the handout has focus', () => {
    const { update } = view({ currentSlide: 1 })
    const blank = screen.getByRole('textbox', { name: 'Blank 1' })
    act(() => blank.focus())
    scrolled.mockClear()
    update({ currentSlide: 3 })
    expect(section('Loops')).toHaveAttribute('aria-current', 'true') // still marked
    expect(scrolled).not.toHaveBeenCalled()
    act(() => blank.blur())
    update({ currentSlide: 4 })
    expect(scrolled.mock.contexts).toEqual([section('More loops')])
  })

  it('does not scroll within 5 s of the student scrolling it; its own scrolling does not count', () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    const t0 = new Date('2026-12-06T09:00:00Z').getTime()
    vi.setSystemTime(t0)
    const { update, root } = view({ currentSlide: 1 })
    // the scroll events that follow its own scrollIntoView are not the student's
    fireEvent.scroll(root)
    scrolled.mockClear()
    update({ currentSlide: 3 })
    expect(scrolled).toHaveBeenCalledTimes(1)

    vi.setSystemTime(t0 + 2000)
    fireEvent.scroll(root)
    scrolled.mockClear()
    update({ currentSlide: 4 })
    vi.setSystemTime(t0 + 2000 + 4900)
    update({ currentSlide: 1 })
    expect(scrolled).not.toHaveBeenCalled()
    vi.setSystemTime(t0 + 2000 + 5100)
    update({ currentSlide: 3 })
    expect(scrolled.mock.contexts).toEqual([section('Loops')])
  })

  it('does not scroll within 5 s of the student touching it', () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    const t0 = new Date('2026-12-06T09:00:00Z').getTime()
    vi.setSystemTime(t0)
    const { update, root } = view({ currentSlide: 1 })
    fireEvent.touchStart(root)
    scrolled.mockClear()
    update({ currentSlide: 3 })
    expect(scrolled).not.toHaveBeenCalled()
    vi.setSystemTime(t0 + 5100)
    update({ currentSlide: 4 })
    expect(scrolled.mock.contexts).toEqual([section('More loops')])
  })
})

describe('StudentHandout: blanks before release', () => {
  it('each is an input labelled by its number, with the four attributes, showing its value', () => {
    view({ values: { 30: 'for', 31: 'de' } })
    expect(screen.getByRole('textbox', { name: 'Blank 1' })).toHaveValue('for')
    expect(screen.getByRole('textbox', { name: 'Blank 2' })).toHaveValue('de')
    expect(screen.getByRole('textbox', { name: 'Blank 3' })).toHaveValue('')
    for (const input of screen.getAllByRole('textbox')) {
      expect(input).toHaveAttribute('maxlength', '200')
      expect(input).toHaveAttribute('autocapitalize', 'off')
      expect(input).toHaveAttribute('autocorrect', 'off')
      expect(input).toHaveAttribute('spellcheck', 'false')
    }
    expect(screen.getByRole('textbox', { name: 'Blank 2' })).toHaveClass('sh-code')
    expect(screen.getByRole('textbox', { name: 'Blank 1' })).not.toHaveClass('sh-code')
  })

  it('locked (the release is seen, its handout not yet here), every input is read-only', () => {
    const { update } = view({ values: { 30: 'for' } })
    for (const input of screen.getAllByRole('textbox')) expect(input).not.toHaveAttribute('readonly')
    update({ locked: true })
    expect(screen.getAllByRole('textbox')).toHaveLength(3)
    for (const input of screen.getAllByRole('textbox')) expect(input).toHaveAttribute('readonly')
    expect(screen.getByRole('textbox', { name: 'Blank 1' })).toHaveValue('for')
  })

  it('typing reports the blank and its new value', () => {
    const { onChange } = view()
    fireEvent.change(screen.getByRole('textbox', { name: 'Blank 3' }), { target: { value: 'ret' } })
    expect(onChange).toHaveBeenCalledWith(32, 'ret')
  })
})

describe('StudentHandout: after release', () => {
  it('is read-only: right, wrong with the answer beside it, and empty', () => {
    view({ data: released, values: {} })
    expect(screen.queryAllByRole('textbox')).toHaveLength(0)
    // wrong: the value struck through, the first accepted answer beside it
    expect(screen.getByText('while').tagName).toBe('S')
    expect(screen.getByText('Answer: for')).toBeInTheDocument()
    // right: the value, and "Right" for screen readers
    const right = screen.getByText('def')
    expect(right.tagName).not.toBe('S')
    expect(right.parentElement).toHaveTextContent('def Right')
    expect(screen.getByText('Right')).toHaveClass('sr-only')
    // empty
    expect(screen.getByText('No answer · Answer: return')).toBeInTheDocument()
    expect(screen.getByText(/read-only/i)).toBeInTheDocument()
  })

  it('a blank with no accepted answer shows the value with no verdict', () => {
    view({
      data: {
        ...released,
        results: { ...released.results, 30: { correct: false, accepted: [] } },
      },
    })
    expect(screen.getByText('while').tagName).not.toBe('S')
    expect(screen.queryByText(/Answer: $/)).toBeNull()
    expect(screen.queryByText(/undefined/)).toBeNull()
  })
})
