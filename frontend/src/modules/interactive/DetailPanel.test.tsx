import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { DashboardStep, InteractiveDetail, StepEvent } from '../../lib/types'
import { ORIGIN, server } from '../../test/msw'
import { until } from '../../test/runWorld'
import DetailPanel from './DetailPanel'

const step: DashboardStep = {
  id: 14, position: 1, type: 'interactive', title: 'Angles',
  summary: { done: 1, of: 3, mean_score_pct: 60 },
}
const student = (over: Partial<InteractiveDetail['students'][number]>) => ({
  id: 1, name: 'Aisha', progress: 1, score: 7, max: 10, completed: true, seconds: 130,
  last_event: { name: 'answer', at: '2026-12-06T10:00:00Z' }, dropped: 0, ...over,
})
const detail = (over: Partial<InteractiveDetail> = {}): InteractiveDetail => ({
  students: [
    student({}),
    student({ id: 2, name: 'Ben', progress: 0.4, score: 1, max: 2, completed: false, seconds: 20, dropped: 3 }),
    student({ id: 3, name: 'Cy', progress: null, score: null, max: null, completed: false, seconds: 0, last_event: null }),
  ],
  done: 1, of: 3, mean_score_pct: 60,
  events_by_name: [{ name: 'answer', count: 5 }, { name: 'start', count: 2 }],
  ...over,
})

interface World { detail: InteractiveDetail; events: StepEvent[]; reads: number; eventReads: string[] }
function serve(over: Partial<World> = {}): World {
  const w: World = { detail: detail(), events: [], reads: 0, eventReads: [], ...over }
  server.use(
    http.get(`${ORIGIN}/api/teacher/runs/9/steps/14`, () => {
      w.reads += 1
      return HttpResponse.json({ type: 'interactive', detail: w.detail })
    }),
    http.get(`${ORIGIN}/api/teacher/runs/9/steps/14/students/:sid/events`, ({ params }) => {
      w.eventReads.push(String(params.sid))
      return HttpResponse.json({ events: w.events })
    }),
  )
  return w
}

afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

describe('interactive DetailPanel', () => {
  it('shows the class figures, each student and the events by name', async () => {
    serve()
    render(<DetailPanel runId={9} step={step} />)
    expect(await screen.findByText('1 of 3 done · mean score 60%')).toBeInTheDocument()
    const table = screen.getByRole('table', { name: 'Students' })
    const rows = within(table).getAllByRole('row')
    expect(rows).toHaveLength(1 + 3)
    expect(within(rows[1]).getByText('Aisha')).toBeInTheDocument()
    expect(within(rows[1]).getByText('7/10')).toBeInTheDocument()
    expect(within(rows[1]).getByText('Done')).toBeInTheDocument()
    expect(within(rows[1]).getByText('2 min')).toBeInTheDocument()
    expect(within(rows[1]).getByText(/answer/)).toBeInTheDocument()
    expect(within(rows[2]).getByText(/3 dropped/)).toBeInTheDocument()
    expect(within(rows[3]).getByText('Cy')).toBeInTheDocument()
    expect(within(rows[3]).queryByText(/answer/)).toBeNull()
    const byName = screen.getByRole('list', { name: 'Events by name' })
    expect(within(byName).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['answer · 5', 'start · 2'])
  })

  it('polls every 5 seconds while open and stops on unmount', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    const w = serve()
    const { unmount } = render(<DetailPanel runId={9} step={step} />)
    await until(() => { expect(w.reads).toBe(1) })
    await act(async () => { vi.advanceTimersByTime(4900) })
    expect(w.reads).toBe(1)
    await act(async () => { vi.advanceTimersByTime(200) })
    await until(() => { expect(w.reads).toBe(2) })
    w.detail = detail({ done: 2, mean_score_pct: 80 })
    await act(async () => { vi.advanceTimersByTime(5000) })
    await until(() => { expect(screen.getByText('2 of 3 done · mean score 80%')).toBeInTheDocument() })
    unmount()
    const before = w.reads
    await act(async () => { vi.advanceTimersByTime(20000) })
    expect(w.reads).toBe(before)
  })

  it('shows a student\'s events as text, newest first, and hides them again', async () => {
    const w = serve({
      events: [
        { name: 'answer', data: { q: 2, html: '<img src=x onerror=alert(1)>' }, at: '2026-12-06T10:00:05Z' },
        { name: 'start', data: null, at: '2026-12-06T10:00:00Z' },
      ],
    })
    render(<DetailPanel runId={9} step={step} />)
    const user = userEvent.setup()
    await screen.findByText('Aisha')
    const buttons = screen.getAllByRole('button', { name: 'Events' })
    expect(buttons).toHaveLength(3)
    await user.click(buttons[0])
    const list = await screen.findByRole('list', { name: 'Events for Aisha' })
    const items = within(list).getAllByRole('listitem')
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent('answer')
    expect(items[0]).toHaveTextContent('{"q":2,"html":"<img src=x onerror=alert(1)>"}')
    expect(items[0].querySelector('img')).toBeNull()
    expect(items[1]).toHaveTextContent('start')
    expect(items[1]).toHaveTextContent('null')
    expect(w.eventReads).toEqual(['1'])
    await user.click(screen.getByRole('button', { name: 'Hide events' }))
    expect(screen.queryByRole('list', { name: 'Events for Aisha' })).toBeNull()
  })

  it("switching to another student never shows the last one's events under the new name", async () => {
    let releaseBen = () => {}
    const held = new Promise<void>((r) => { releaseBen = r })
    serve()
    server.use(http.get(`${ORIGIN}/api/teacher/runs/9/steps/14/students/:sid/events`, async ({ params }) => {
      if (params.sid === '2') {
        await held
        return HttpResponse.json({ events: [{ name: 'ben-tap', data: null, at: '2026-12-06T10:00:09Z' }] })
      }
      return HttpResponse.json({ events: [{ name: 'aisha-tap', data: null, at: '2026-12-06T10:00:01Z' }] })
    }))
    render(<DetailPanel runId={9} step={step} />)
    const user = userEvent.setup()
    await screen.findByText('Aisha')
    await user.click(screen.getAllByRole('button', { name: 'Events' })[0])
    expect(await screen.findByRole('list', { name: 'Events for Aisha' })).toHaveTextContent('aisha-tap')
    await user.click(screen.getAllByRole('button', { name: 'Events' })[0]) // Ben's: Aisha's reads Hide events
    expect(screen.getByRole('button', { name: 'Hide events' })).toBe(
      within(screen.getAllByRole('row')[2]).getByRole('button'))
    expect(screen.queryByRole('list', { name: 'Events for Ben' })).toBeNull()
    expect(screen.queryByText('aisha-tap')).toBeNull()
    expect(screen.getByText('Loading…')).toBeInTheDocument()
    releaseBen()
    expect(await screen.findByRole('list', { name: 'Events for Ben' })).toHaveTextContent('ben-tap')
  })

  it('says so for a student with no events', async () => {
    serve({ events: [] })
    render(<DetailPanel runId={9} step={step} />)
    await userEvent.setup().click((await screen.findAllByRole('button', { name: 'Events' }))[2])
    expect(await screen.findByText('No events yet.')).toBeInTheDocument()
  })

  it('shows the server\'s reason when it cannot load', async () => {
    server.use(http.get(`${ORIGIN}/api/teacher/runs/9/steps/14`, () =>
      HttpResponse.json({ detail: 'no detail for that step' }, { status: 404 })))
    render(<DetailPanel runId={9} step={step} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('no detail for that step')
  })
})
