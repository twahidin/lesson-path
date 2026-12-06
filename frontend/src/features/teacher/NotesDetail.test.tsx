import { act, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { RunNotesDetail } from '../handout/types'
import { serveRun, until } from '../../test/runWorld'
import NotesDetail from './NotesDetail'

const detail = (over: Partial<RunNotesDetail['blanks'][number]> = {}): RunNotesDetail => ({
  released: false,
  blanks: [
    { id: 5, number: 3, section: 'Loops', answers: ['for'], filled: 5, correct: 2, right_pct: 40,
      top_wrong: { value: 'while', names: ['Ana', 'Ben'] }, ...over },
    { id: 6, number: 4, section: 'Loops', answers: ['if', 'else'], filled: 0, correct: 0, right_pct: 0,
      top_wrong: null },
  ],
})

afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

describe('NotesDetail', () => {
  it('lists each blank with its right share and the commonest wrong answer', async () => {
    serveRun({ detail: detail() })
    render(<NotesDetail rid={9} onClose={() => {}} />)
    expect(await screen.findByText('Blank 3 · 40% right · most common wrong: "while" (Ana, Ben)')).toBeInTheDocument()
    expect(screen.getByText('Blank 4 · 0% right')).toBeInTheDocument()
    expect(screen.getByText(/accepted: if, else/)).toBeInTheDocument()
  })

  it('polls every 5 seconds while open and stops when closed', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const world = serveRun({ detail: detail() })
    const { unmount } = render(<NotesDetail rid={9} onClose={() => {}} />)
    const reads = () => world.calls.filter((c) => c.path === '/handout').length
    await until(() => { expect(reads()).toBe(1) })
    await act(async () => { vi.advanceTimersByTime(4900) })
    expect(reads()).toBe(1)
    await act(async () => { vi.advanceTimersByTime(200) })
    await until(() => { expect(reads()).toBe(2) })
    world.detail = detail({ right_pct: 60 })
    await act(async () => { vi.advanceTimersByTime(5000) })
    expect(await screen.findByText(/Blank 3 · 60% right/)).toBeInTheDocument()
    unmount()
    const before = reads()
    await act(async () => { vi.advanceTimersByTime(20000) })
    expect(reads()).toBe(before)
  })

  it('Escape closes it', async () => {
    serveRun({ detail: detail() })
    const onClose = vi.fn()
    render(<NotesDetail rid={9} onClose={onClose} />)
    await screen.findByText(/Blank 3/)
    act(() => { document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })) })
    expect(onClose).toHaveBeenCalled()
  })

  it('focuses Close on open and keeps the list in its own scrolling box', async () => {
    serveRun({ detail: detail() })
    render(<NotesDetail rid={9} onClose={() => {}} />)
    expect(screen.getByRole('button', { name: 'Close' })).toHaveFocus()
    const list = (await screen.findByText(/Blank 3/)).closest('ul')
    expect(list).toHaveClass('notes-list')
    expect(screen.getByRole('dialog')).toHaveClass('notes-detail')
  })
})
