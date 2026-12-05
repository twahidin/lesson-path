import { act, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { serveRun, until, type RunWorld } from '../../test/runWorld'
import PresenterPage from './PresenterPage'

function mount(over: Partial<RunWorld> = {}) {
  const world = serveRun(over)
  const view = render(
    <MemoryRouter initialEntries={['/teacher/runs/9/present']}>
      <Routes><Route path="/teacher/runs/:rid/present" element={<PresenterPage />} /></Routes>
    </MemoryRouter>,
  )
  return { world, view }
}
const moves = (w: RunWorld) => w.calls.filter((c) => c.path === '/move').map((c) => c.body)

afterEach(() => { vi.useRealTimers() })

describe('PresenterPage', () => {
  it('shows only the current slide, with no controls', async () => {
    const { view } = mount()
    const img = await screen.findByAltText('Slide 2')
    expect(img.getAttribute('src')).toMatch(/\/api\/files\/img2$/)
    expect(screen.queryAllByRole('button')).toHaveLength(0)
    expect(screen.queryAllByRole('heading')).toHaveLength(0)
    expect(view.container.querySelectorAll('img')).toHaveLength(1)
  })

  it.each([['ArrowRight'], [' '], ['PageDown']])('%j moves next', async (key) => {
    const { world } = mount()
    await screen.findByAltText('Slide 2')
    fireEvent.keyDown(window, { key })
    await until(() => { expect(moves(world)).toHaveLength(1) })
    expect(moves(world)[0]).toEqual({ direction: 'next', expected_step: 1, expected_slide: 1 })
    expect(await screen.findByAltText('Slide 3')).toBeInTheDocument()
  })

  it.each([['ArrowLeft'], ['PageUp']])('%j moves back', async (key) => {
    const { world } = mount()
    await screen.findByAltText('Slide 2')
    fireEvent.keyDown(window, { key })
    await until(() => { expect(moves(world)).toHaveLength(1) })
    expect(moves(world)[0]).toEqual({ direction: 'back', expected_step: 1, expected_slide: 1 })
  })

  it('a click moves next', async () => {
    const { world } = mount()
    fireEvent.click(await screen.findByAltText('Slide 2'))
    await until(() => { expect(moves(world)).toHaveLength(1) })
    expect(moves(world)[0]).toMatchObject({ direction: 'next' })
  })

  it('keys and clicks that arrive while a move is in flight are ignored', async () => {
    const { world } = mount({ delayMs: 80 })
    const img = await screen.findByAltText('Slide 2')
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.click(img)
    fireEvent.keyDown(window, { key: 'ArrowLeft' })
    await until(() => { expect(screen.getByAltText('Slide 3')).toBeTruthy() })
    expect(moves(world)).toHaveLength(1)
  })

  it('ignores other keys and modified keys', async () => {
    const { world } = mount()
    await screen.findByAltText('Slide 2')
    fireEvent.keyDown(window, { key: 'a' })
    fireEvent.keyDown(window, { key: 'ArrowRight', metaKey: true })
    await new Promise((r) => setTimeout(r, 50))
    expect(moves(world)).toHaveLength(0)
  })

  it('a move the server never answers says so after 8 s, and the next press goes through', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const { world } = mount({ delayMs: 60_000 })
    await until(() => { expect(screen.getByAltText('Slide 2')).toBeTruthy() })
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    await until(() => { expect(moves(world)).toHaveLength(1) })
    await act(() => vi.advanceTimersByTimeAsync(8_100))
    await until(() => { expect(screen.getByRole('status').textContent).toBe("Couldn't reach the server. Try again.") })
    world.delayMs = 0
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    await until(() => { expect(moves(world)).toHaveLength(2) })
  })

  it('shows a refused move for two seconds, then removes it; a new refusal restarts the two seconds', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const { world } = mount()
    await until(() => { expect(screen.getByAltText('Slide 2')).toBeTruthy() })
    const refuse = () => { world.refuse = { suffix: '/move', status: 409, detail: 'This is the last step' } }
    refuse()
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    await until(() => { expect(screen.getByRole('status').textContent).toBe('This is the last step') })
    await act(() => vi.advanceTimersByTimeAsync(1500))
    refuse()
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    await until(() => { expect(moves(world)).toHaveLength(2) })
    await act(() => vi.advanceTimersByTimeAsync(1500)) // 3 s after the first, 1.5 s after the second
    expect(screen.getByRole('status').textContent).toBe('This is the last step')
    await act(() => vi.advanceTimersByTimeAsync(600))
    expect(screen.queryByRole('status')).toBeNull()
  })
})
