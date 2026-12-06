import { act, fireEvent, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Step } from '../../lib/types'
import { change, runOf, serveRun, until, type RunWorld } from '../../test/runWorld'
import { renderRoute } from '../../test/router'
import PresenterPage from './PresenterPage'

function mount(over: Partial<RunWorld> = {}) {
  const world = serveRun(over)
  const view = renderRoute(<PresenterPage />, {
    path: '/teacher/runs/:rid/present', url: '/teacher/runs/9/present',
  })
  return { world, view }
}
const moves = (w: RunWorld) => w.calls.filter((c) => c.path === '/move').map((c) => c.body)

afterEach(() => { vi.useRealTimers() })

describe('PresenterPage', () => {
  it('shows only the current slide, with no controls but Full screen', async () => {
    const { view } = mount()
    const img = await screen.findByAltText('Slide 2')
    expect(img.getAttribute('src')).toMatch(/\/api\/files\/img2$/)
    expect(screen.getAllByRole('button').map((b) => b.textContent)).toEqual(['Full screen'])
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

  describe('after the window regains focus', () => {
    it('a click within 500 ms is the one that focused the window, so it does not move', async () => {
      vi.useFakeTimers({ toFake: ['Date'] })
      const { world } = mount()
      const img = await screen.findByAltText('Slide 2')
      fireEvent.focus(window)
      vi.advanceTimersByTime(400)
      fireEvent.click(img)
      await new Promise((r) => setTimeout(r, 50))
      expect(moves(world)).toHaveLength(0)
    })

    it('a click 600 ms after does move', async () => {
      vi.useFakeTimers({ toFake: ['Date'] })
      const { world } = mount()
      const img = await screen.findByAltText('Slide 2')
      fireEvent.focus(window)
      vi.advanceTimersByTime(600)
      fireEvent.click(img)
      await until(() => { expect(moves(world)).toHaveLength(1) })
    })

    it('a key press right after focus still moves', async () => {
      const { world } = mount()
      await screen.findByAltText('Slide 2')
      fireEvent.focus(window)
      fireEvent.keyDown(window, { key: 'ArrowRight' })
      await until(() => { expect(moves(world)).toHaveLength(1) })
    })
  })

  describe('full screen', () => {
    const setFullscreenElement = (el: Element | null) =>
      Object.defineProperty(document, 'fullscreenElement', { configurable: true, get: () => el })
    afterEach(() => {
      setFullscreenElement(null)
      delete (document.documentElement as unknown as Record<string, unknown>).requestFullscreen
      delete (document as unknown as Record<string, unknown>).exitFullscreen
    })
    const spies = () => {
      const request = vi.fn().mockResolvedValue(undefined)
      const exit = vi.fn().mockResolvedValue(undefined)
      document.documentElement.requestFullscreen = request
      document.exitFullscreen = exit
      return { request, exit }
    }

    it('the key f and the Full screen button enter full screen, and neither moves the lesson', async () => {
      const { request, exit } = spies()
      const { world } = mount()
      await screen.findByAltText('Slide 2')
      fireEvent.keyDown(window, { key: 'f' })
      expect(request).toHaveBeenCalledTimes(1)
      fireEvent.click(screen.getByRole('button', { name: 'Full screen' }))
      expect(request).toHaveBeenCalledTimes(2)
      expect(exit).not.toHaveBeenCalled()
      await new Promise((r) => setTimeout(r, 50))
      expect(moves(world)).toHaveLength(0)
    })

    it('while full screen is on, they leave it instead', async () => {
      const { request, exit } = spies()
      setFullscreenElement(document.documentElement)
      mount()
      await screen.findByAltText('Slide 2')
      fireEvent.keyDown(window, { key: 'f' })
      expect(exit).toHaveBeenCalledTimes(1)
      fireEvent.click(screen.getByRole('button', { name: 'Full screen' }))
      expect(exit).toHaveBeenCalledTimes(2)
      expect(request).not.toHaveBeenCalled()
    })
  })

  it('a new step gets a new frame: one interactive\'s preview memory never reaches the next', async () => {
    const file = 'b2'.repeat(32)
    const interactive = (id: number, title: string): Step => ({
      id, position: id - 31, type: 'interactive', title, settings: { file, name: 'page.html' },
    })
    const { world } = mount({
      run: runOf({ steps: [interactive(31, 'Part A'), interactive(32, 'Part B')], current_step: 0, current_slide: 0, slides: [] }),
    })
    const as = (f: HTMLElement) => f as HTMLIFrameElement
    const send = (f: HTMLIFrameElement, data: unknown) =>
      act(() => { window.dispatchEvent(new MessageEvent('message', { data, source: f.contentWindow })) })

    const a = as(await screen.findByTitle('Part A'))
    const postA = vi.spyOn(a.contentWindow!, 'postMessage').mockImplementation(() => {})
    send(a, { tlp: 1, id: 's-1', call: 'save', state: { from: 'A' } })
    await until(() => { expect(postA).toHaveBeenCalledWith({ tlp: 1, id: 's-1', ok: true, value: null }, '*') })

    change(world, { current_step: 1 })
    const b = as(await screen.findByTitle('Part B', undefined, { timeout: 3000 }))
    expect(b).not.toBe(a) // the same file in a fresh frame, so the page loads again
    const postB = vi.spyOn(b.contentWindow!, 'postMessage').mockImplementation(() => {})
    send(b, { tlp: 1, id: 'l-1', call: 'load' })
    await until(() => { expect(postB).toHaveBeenCalledWith({ tlp: 1, id: 'l-1', ok: true, value: null }, '*') })
  })
})
