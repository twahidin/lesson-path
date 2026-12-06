import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import type { Dashboard as DashboardData, DashboardCell, DashboardStudent } from '../../lib/types'
import { ORIGIN, server } from '../../test/msw'
import Dashboard from './Dashboard'

const cell = (status: DashboardCell['status'], over: Partial<DashboardCell> = {}): DashboardCell => ({
  status, progress: null, score: null, max: null, seconds: 0, ...over,
})
const OPENED = cell('opened')
const NOT_STARTED = cell('not_started')

const student = (over: Partial<DashboardStudent>): DashboardStudent => ({
  id: 1, name: 'Aisha', online: true, view_step: 0, done: false, stuck: false,
  steps: { '11': OPENED, '12': NOT_STARTED }, notes: null, ...over,
})
const data = (over: Partial<DashboardData> = {}): DashboardData => ({
  students: [
    student({}),
    student({ id: 2, name: 'Bo', online: false, view_step: 1, steps: { '11': OPENED, '12': OPENED } }),
    student({ id: 3, name: 'Cy', online: false, view_step: null, steps: { '11': NOT_STARTED, '12': NOT_STARTED } }),
    student({ id: 4, name: 'Di', view_step: 2, done: true, steps: { '11': OPENED, '12': OPENED } }),
    student({ id: 5, name: 'Ed', view_step: 1, stuck: true }),
  ],
  steps: [
    { id: 11, position: 0, type: 'slides', title: 'Intro', summary: { viewed: 4, of: 5 } },
    { id: 12, position: 1, type: 'slides', title: 'Explore', summary: { viewed: 3, of: 5 } },
  ],
  online: 3, of: 5, notes: null, ...over,
})
const row = (name: string) =>
  screen.getAllByRole('row').find((r) => r.querySelector('td')?.textContent?.startsWith(name)) as HTMLElement

describe('Dashboard', () => {
  it('is a table captioned Students with the online count in the header line', () => {
    render(<Dashboard runId={9} dashboard={data({ online: 24, of: 31 })} />)
    expect(screen.getByRole('table', { name: 'Students' })).toBeInTheDocument()
    expect(screen.getByText('24 of 31 online')).toBeInTheDocument()
  })

  it('shows one row per student with a worded online dot and the current step', () => {
    render(<Dashboard runId={9} dashboard={data()} />)
    const rows = screen.getAllByRole('row')
    expect(rows).toHaveLength(1 + 5)
    expect(within(row('Aisha')).getByText('online')).toBeInTheDocument()
    expect(within(row('Aisha')).getByText('Step 1 · Intro', { selector: '.dash-where' })).toBeInTheDocument()
    expect(within(row('Bo')).getByText('offline')).toBeInTheDocument()
    expect(within(row('Bo')).getByText('Step 2 · Explore', { selector: '.dash-where' })).toBeInTheDocument()
    expect(within(row('Cy')).getByText('Not joined')).toBeInTheDocument()
    expect(within(row('Di')).getByText('Done')).toBeInTheDocument()
  })

  it('has a column per step with its summary and each cell Opened or a dash', () => {
    render(<Dashboard runId={9} dashboard={data()} />)
    const head = screen.getByRole('columnheader', { name: /Intro/ })
    expect(within(head).getByText('4 of 5 viewed')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /Explore/ })).toHaveTextContent('3 of 5 viewed')
    const cells = within(row('Aisha')).getAllByRole('cell')
    expect(cells.map((c) => c.textContent)).toEqual(['Aisha online', 'Step 1 · Intro', 'Opened', '—'])
    expect(within(row('Bo')).getAllByRole('cell').slice(2).map((c) => c.textContent)).toEqual(['Opened', 'Opened'])
    expect(within(row('Cy')).getAllByRole('cell').slice(2).map((c) => c.textContent)).toEqual(['—', '—'])
  })

  it('reads a slides cell by its status: a dash, Opened, In progress or Done', () => {
    render(<Dashboard runId={9} dashboard={data({
      students: [
        student({ steps: { '11': cell('in_progress', { progress: 0.5 }), '12': cell('done', { progress: 1 }) } }),
        student({ id: 2, name: 'Bo', steps: { '11': cell('not_started', { seconds: 0 }), '12': cell('opened', { seconds: 40 }) } }),
      ],
      online: 2, of: 2,
    })} />)
    expect(within(row('Aisha')).getAllByRole('cell').slice(2).map((c) => c.textContent)).toEqual(['In progress', 'Done'])
    expect(within(row('Bo')).getAllByRole('cell').slice(2).map((c) => c.textContent)).toEqual(['—', 'Opened'])
  })

  it('a step type this device does not know shows no summary, and its cells by status', () => {
    render(<Dashboard runId={9} dashboard={data({
      students: [student({ steps: { '11': OPENED, '13': cell('done') } })],
      steps: [
        { id: 11, position: 0, type: 'slides', title: 'Intro', summary: { viewed: 4, of: 5 } },
        { id: 13, position: 1, type: 'poll', title: 'Vote', summary: { viewed: 9, of: 9, done: 1, of_: 2 } },
      ],
      online: 1, of: 1,
    })} />)
    expect(screen.getByRole('columnheader', { name: /Vote/ }).querySelector('.dash-summary')?.textContent).toBe('')
    expect(within(row('Aisha')).getAllByRole('cell').slice(2).map((c) => c.textContent)).toEqual(['Opened', 'Done'])
  })

  it('names a step with no title by its number, and puts the number before a title', () => {
    render(<Dashboard runId={9} dashboard={data({
      steps: [
        { id: 11, position: 0, type: 'slides', title: '', summary: { viewed: 4, of: 5 } },
        { id: 12, position: 1, type: 'slides', title: 'Explore', summary: { viewed: 3, of: 5 } },
      ],
    })} />)
    expect(within(row('Aisha')).getByText('Step 1', { selector: '.dash-where' })).toBeInTheDocument()
    expect(within(row('Bo')).getByText('Step 2 · Explore', { selector: '.dash-where' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /^Step 1/ })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /^Step 2 · Explore/ })).toBeInTheDocument()
    expect(screen.queryByText(/Untitled/)).toBeNull()
  })

  it('flags only stuck students with the word Stuck', () => {
    render(<Dashboard runId={9} dashboard={data()} />)
    expect(within(row('Ed')).getByText('Stuck')).toBeInTheDocument()
    expect(screen.getAllByText('Stuck')).toHaveLength(1)
  })

  it('says so when the class has no students', () => {
    render(<Dashboard runId={9} dashboard={data({ students: [], online: 0, of: 0 })} />)
    expect(screen.getByText('0 of 0 online')).toBeInTheDocument()
    expect(screen.getByText('No students in this class yet.')).toBeInTheDocument()
  })
})

describe('Dashboard notes column', () => {
  const withNotes = () => data({
    students: [
      student({ notes: { filled: 8, correct: 6 } }),
      student({ id: 2, name: 'Bo', notes: { filled: 0, correct: 0 } }),
    ],
    online: 2, of: 2,
    notes: { blanks: 12, filled_pct: 70, right_pct: 82 },
  })

  it('shows "8 of 12 · 6 right" in a cell and the percentages in the header', () => {
    render(<Dashboard runId={9} dashboard={withNotes()} />)
    const head = screen.getByRole('columnheader', { name: /^Notes:/ })
    expect(head).toHaveTextContent('Notes: 70% filled, 82% right')
    expect(within(row('Aisha')).getAllByRole('cell').at(-1)).toHaveTextContent('8 of 12 · 6 right')
    expect(within(row('Bo')).getAllByRole('cell').at(-1)).toHaveTextContent('0 of 12 · 0 right')
  })

  it('Details calls onDetails', async () => {
    const onDetails = vi.fn()
    render(<Dashboard runId={9} dashboard={withNotes()} onDetails={onDetails} />)
    await userEvent.setup().click(screen.getByRole('button', { name: 'Details' }))
    expect(onDetails).toHaveBeenCalledTimes(1)
  })

  it('has no Notes column without a handout', () => {
    render(<Dashboard runId={9} dashboard={data()} />)
    expect(screen.queryByRole('columnheader', { name: /Notes/ })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Details' })).toBeNull()
    expect(screen.getAllByRole('columnheader')).toHaveLength(4)
  })
})

describe('Dashboard interactive column', () => {
  const quiz = (over: Partial<DashboardData> = {}) => data({
    students: [
      student({ steps: { '11': OPENED, '14': cell('done', { progress: 1, score: 7, max: 10, seconds: 250 }) } }),
      student({ id: 2, name: 'Bo', steps: { '11': OPENED, '14': cell('in_progress', { progress: 0.4, seconds: 75 }) } }),
      student({ id: 3, name: 'Cy', steps: { '11': OPENED, '14': cell('opened', { seconds: 20 }) } }),
      student({ id: 4, name: 'Di', steps: { '11': OPENED, '14': NOT_STARTED } }),
    ],
    steps: [
      { id: 11, position: 0, type: 'slides', title: 'Intro', summary: { viewed: 4, of: 4 } },
      { id: 14, position: 1, type: 'interactive', title: 'Angles', summary: { done: 1, of: 4, mean_score_pct: 70 } },
    ],
    online: 4, of: 4,
    ...over,
  })
  const quizCell = (name: string) => within(row(name)).getAllByRole('cell')[3]

  it('the column summary is the module\'s: done of the class, with the mean score', () => {
    render(<Dashboard runId={9} dashboard={quiz()} />)
    expect(screen.getByRole('columnheader', { name: /Angles/ })).toHaveTextContent('1 of 4 done · mean score 70%')
    expect(screen.getByRole('columnheader', { name: /Intro/ })).toHaveTextContent('4 of 4 viewed')
  })

  it('leaves the mean out when nobody has a score', () => {
    const d = quiz()
    d.steps[1].summary = { done: 0, of: 4, mean_score_pct: null }
    render(<Dashboard runId={9} dashboard={d} />)
    const head = screen.getByRole('columnheader', { name: /Angles/ })
    expect(head).toHaveTextContent('0 of 4 done')
    expect(head).not.toHaveTextContent(/mean/)
  })

  it('shows progress, the score, Done and the time spent', () => {
    render(<Dashboard runId={9} dashboard={quiz()} />)
    const done = quizCell('Aisha')
    expect(within(done).getByRole('progressbar', { name: 'Progress' })).toHaveAttribute('value', '1')
    expect(within(done).getByText('7/10')).toBeInTheDocument()
    expect(within(done).getByText('Done')).toBeInTheDocument()
    expect(within(done).getByText('4 min')).toBeInTheDocument()

    const going = quizCell('Bo')
    expect(within(going).getByRole('progressbar', { name: 'Progress' })).toHaveAttribute('value', '0.4')
    expect(within(going).queryByText('Done')).toBeNull()
    expect(within(going).queryByText(/\//)).toBeNull()
    expect(within(going).getByText('1 min')).toBeInTheDocument()
  })

  it('a cell opened with nothing reported shows Opened and the seconds; one not started a dash', () => {
    render(<Dashboard runId={9} dashboard={quiz()} />)
    expect(within(quizCell('Cy')).queryByRole('progressbar')).toBeNull()
    expect(quizCell('Cy')).toHaveTextContent('Opened')
    expect(quizCell('Cy')).toHaveTextContent('20 s')
    expect(quizCell('Di').textContent).toBe('—')
  })
})

describe('Dashboard interactive details', () => {
  const withInteractive = () => data({
    steps: [
      { id: 11, position: 0, type: 'slides', title: 'Intro', summary: { viewed: 4, of: 5 } },
      { id: 14, position: 1, type: 'interactive', title: 'Angles', summary: { done: 1, of: 5, mean_score_pct: 70 } },
    ],
  })

  it('a slides column has no Details button', () => {
    render(<Dashboard runId={9} dashboard={data()} />)
    expect(screen.queryByRole('button', { name: 'Details' })).toBeNull()
  })

  it('an interactive column has one, which opens that step\'s panel and Close shuts it', async () => {
    server.use(http.get(`${ORIGIN}/api/teacher/runs/9/steps/14`, () => HttpResponse.json({
      type: 'interactive',
      detail: { students: [], done: 1, of: 5, mean_score_pct: 70, events_by_name: [] },
    })))
    render(<Dashboard runId={9} dashboard={withInteractive()} />)
    const buttons = screen.getAllByRole('button', { name: 'Details' })
    expect(buttons).toHaveLength(1)
    expect(buttons[0].closest('th')).toHaveTextContent('Step 2 · Angles')
    const user = userEvent.setup()
    await user.click(buttons[0])
    expect(await screen.findByRole('dialog', { name: /Angles/ })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
