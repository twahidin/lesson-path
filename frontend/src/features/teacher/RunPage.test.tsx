import { act, fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { change, runOf, serveRun, until, type RunWorld } from '../../test/runWorld'
import { renderRoute } from '../../test/router'
import RunPage from './RunPage'

function mount(over: Partial<RunWorld> = {}) {
  const world = serveRun(over)
  renderRoute(<RunPage />, {
    path: '/teacher/runs/:rid',
    url: '/teacher/runs/9',
    routes: [{ path: '/teacher', element: <p>console home</p> }],
  })
  return world
}
const ready = async () => { await screen.findByText('Step 2 of 4 · Slide 1 of 2') }
const posted = (w: RunWorld, path: string) => w.calls.filter((c) => c.path === path)

afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

describe('RunPage position and notes', () => {
  it('shows the step, the slide within the step, the title and the current slide notes', async () => {
    mount()
    await ready()
    expect(screen.getByRole('heading', { name: 'Photosynthesis' })).toBeInTheDocument()
    expect(screen.getByText('Explore')).toBeInTheDocument()
    expect(await screen.findByText('Notes 2')).toBeInTheDocument()
    expect(screen.queryByText('Notes 3')).toBeNull()
    expect(screen.getByAltText('Slide 2').getAttribute('src')).toMatch(/\/api\/files\/t2$/)
  })
})

describe('RunPage notes failing to load', () => {
  it('says so, rather than claiming the slide has no notes, and Try again recovers', async () => {
    const world = mount({ notesFail: 1 })
    await ready()
    expect(await screen.findByText("Couldn't load the speaker notes.")).toBeInTheDocument()
    expect(screen.queryByText('No notes for this slide.')).toBeNull()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Notes 2')).toBeInTheDocument()
    expect(screen.queryByText("Couldn't load the speaker notes.")).toBeNull()
    expect(world.calls.filter((c) => c.path === '/notes')).toHaveLength(2)
  })

  it('a slide whose notes are really empty says there are none', async () => {
    mount({ notes: [1, 2, 3, 4, 5, 6].map((position) => ({ position, notes: '' })) })
    await ready()
    expect(await screen.findByText('No notes for this slide.')).toBeInTheDocument()
    expect(screen.queryByText("Couldn't load the speaker notes.")).toBeNull()
  })
})

describe('RunPage moving', () => {
  it('Next posts the shown step and slide, and applies the answer at once', async () => {
    const world = mount()
    await ready()
    world.muteLive = true // the poll must not be what shows the new position
    await userEvent.setup().click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('Step 2 of 4 · Slide 2 of 2')).toBeInTheDocument()
    expect(world.calls).toContainEqual({
      method: 'POST', path: '/move', body: { direction: 'next', expected_step: 1, expected_slide: 1 },
    })
  })

  it('Back posts direction back', async () => {
    const world = mount()
    await ready()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Back' }))
    await until(() => { expect(posted(world, '/move')).toHaveLength(1) })
    expect(posted(world, '/move')[0].body).toEqual({ direction: 'back', expected_step: 1, expected_slide: 1 })
  })

  it('ignores a second press while a move is in flight', async () => {
    const world = mount({ delayMs: 80 })
    await ready()
    const next = screen.getByRole('button', { name: 'Next' })
    fireEvent.click(next)
    fireEvent.click(next)
    fireEvent.click(next)
    await until(() => { expect(screen.queryByText('Step 2 of 4 · Slide 1 of 2')).toBeNull() })
    expect(posted(world, '/move')).toHaveLength(1)
  })

  it('a refusal shows its message, and the next poll brings the true position', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const world = mount()
    await until(() => { expect(screen.getByText('Step 2 of 4 · Slide 1 of 2')).toBeTruthy() })
    world.refuse = { suffix: '/move', status: 409, detail: 'The lesson has already moved on' }
    // the teacher's other window moved the lesson on; this console has not heard yet
    change(world, { current_step: 2, current_slide: 3 })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await until(() => { expect(screen.getByRole('alert').textContent).toBe('The lesson has already moved on') })
    expect(screen.getByText('Step 2 of 4 · Slide 1 of 2')).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(1000))
    await until(() => { expect(screen.getByText('Step 3 of 4 · Slide 1 of 2')).toBeTruthy() })
  })

  it('clicking a thumbnail in the step strip goes to that slide', async () => {
    const world = mount()
    await ready()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Go to slide 3' }))
    await until(() => { expect(posted(world, '/goto')).toHaveLength(1) })
    expect(posted(world, '/goto')[0].body).toEqual({ step: 1, slide: 2 })
  })
})

describe('RunPage when the server never answers a write', () => {
  const MESSAGE = "Couldn't reach the server. Try again."

  it('a move that never answers is given up after 8 s: the message shows and Next works again', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const world = mount({ delayMs: 60_000 })
    await until(() => { expect(screen.getByText('Step 2 of 4 · Slide 1 of 2')).toBeTruthy() })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await until(() => { expect(posted(world, '/move')).toHaveLength(1) })
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await act(() => vi.advanceTimersByTimeAsync(7_900))
    expect(screen.queryByRole('alert')).toBeNull() // still waiting
    expect(posted(world, '/move')).toHaveLength(1) // and the guard still drops presses
    await act(() => vi.advanceTimersByTimeAsync(200))
    await until(() => { expect(screen.getByRole('alert').textContent).toBe(MESSAGE) })
    world.delayMs = 0
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await until(() => { expect(posted(world, '/move')).toHaveLength(2) })
  })

  it('any other write is given up too, and the page is not left busy', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const world = mount({ delayMs: 60_000 })
    await until(() => { expect(screen.getByText('Step 2 of 4 · Slide 1 of 2')).toBeTruthy() })
    fireEvent.click(screen.getByRole('button', { name: '5 min' }))
    await until(() => { expect(screen.getByRole('button', { name: '10 min' })).toBeDisabled() })
    await act(() => vi.advanceTimersByTimeAsync(8_100))
    await until(() => { expect(screen.getByRole('alert').textContent).toBe(MESSAGE) })
    expect(screen.getByRole('button', { name: '10 min' })).toBeEnabled()
    expect(posted(world, '/timer')).toHaveLength(1)
  })
})

describe('RunPage stretches', () => {
  it('opens a stretch from the picked first and last steps (1-based labels, 0-based values)', async () => {
    const world = mount()
    await ready()
    const user = userEvent.setup()
    await user.selectOptions(screen.getByLabelText('First step'), '1')
    await user.selectOptions(screen.getByLabelText('Last step'), '3')
    await user.click(screen.getByRole('button', { name: 'Open a stretch' }))
    await until(() => { expect(posted(world, '/stretch')).toHaveLength(1) })
    expect(posted(world, '/stretch')[0].body).toEqual({ first: 1, last: 3 })
    expect(await screen.findByText('Students are working through steps 2–4')).toBeInTheDocument()
  })

  it('while open, brings everyone back to the step after it by default', async () => {
    const world = mount({ run: runOf({ stretch: { first: 1, last: 1 } }) })
    await screen.findByText('Students are working through step 2')
    expect((screen.getByLabelText('Bring them back to') as HTMLSelectElement).value).toBe('2')
    await userEvent.setup().click(screen.getByRole('button', { name: 'Bring everyone back' }))
    await until(() => { expect(posted(world, '/stretch/close')).toHaveLength(1) })
    expect(posted(world, '/stretch/close')[0].body).toEqual({ to: 2 })
  })

  it('the default is clamped to the last step', async () => {
    const world = mount({ run: runOf({ stretch: { first: 1, last: 3 } }) })
    await screen.findByText('Students are working through steps 2–4')
    const picker = screen.getByLabelText('Bring them back to') as HTMLSelectElement
    expect(picker.value).toBe('3')
    const user = userEvent.setup()
    await user.selectOptions(picker, '0')
    await user.click(screen.getByRole('button', { name: 'Bring everyone back' }))
    await until(() => { expect(posted(world, '/stretch/close')).toHaveLength(1) })
    expect(posted(world, '/stretch/close')[0].body).toEqual({ to: 0 })
  })
})

describe('RunPage stretch pickers across stretches', () => {
  it('a bring-back step chosen for one stretch does not carry into the next', async () => {
    const world = mount()
    await ready()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Open a stretch' }))
    await screen.findByText('Students are working through step 2')
    await user.selectOptions(screen.getByLabelText('Bring them back to'), '0')
    await user.click(screen.getByRole('button', { name: 'Bring everyone back' }))
    await until(() => { expect(posted(world, '/stretch/close')[0].body).toEqual({ to: 0 }) })
    // back to the plain view, on step 1: the open pickers start from where the class is now
    expect((await screen.findByLabelText('First step') as HTMLSelectElement).value).toBe('0')
    expect((screen.getByLabelText('Last step') as HTMLSelectElement).value).toBe('0')
    await user.selectOptions(screen.getByLabelText('First step'), '2')
    await user.selectOptions(screen.getByLabelText('Last step'), '2')
    await user.click(screen.getByRole('button', { name: 'Open a stretch' }))
    await screen.findByText('Students are working through step 3')
    expect((screen.getByLabelText('Bring them back to') as HTMLSelectElement).value).toBe('3')
  })
})

describe('RunPage timer', () => {
  it('presets and +2 and clear post their seconds', async () => {
    const world = mount()
    await ready()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: '10 min' }))
    await until(() => { expect(screen.getByRole('timer')).toBeTruthy() })
    await user.click(screen.getByRole('button', { name: '+2' }))
    await until(() => { expect(posted(world, '/timer/extend')).toHaveLength(1) })
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    await until(() => { expect(screen.queryByRole('timer')).toBeNull() })
    expect(posted(world, '/timer')[0]).toEqual({ method: 'POST', path: '/timer', body: { seconds: 600 } })
    expect(posted(world, '/timer/extend')[0].body).toEqual({ seconds: 120 })
    expect(world.calls.filter((c) => c.method === 'DELETE')).toHaveLength(1)
  })

  it('reads Time\'s up once the server clock passes the end', async () => {
    mount({ run: runOf({ timer: { ends_at: new Date(Date.now() - 5000).toISOString(), label: '' } }) })
    expect(await screen.findByText("Time's up")).toBeInTheDocument()
  })
})

describe('RunPage ending', () => {
  it('asks before ending, and cancelling posts nothing', async () => {
    const world = mount()
    await ready()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'End lesson' }))
    const dialog = await screen.findByRole('dialog')
    expect(posted(world, '/end')).toHaveLength(0)
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(posted(world, '/end')).toHaveLength(0)
  })

  it('ends on confirm, then offers Reopen, whose refusal shows its message', async () => {
    const world = mount()
    await ready()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'End lesson' }))
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'End lesson' }))
    expect(await screen.findByText('This lesson has ended')).toBeInTheDocument()
    expect(posted(world, '/end')).toHaveLength(1)
    world.refuse = { suffix: '/reopen', status: 409, detail: '3A already has a live lesson' }
    await user.click(screen.getByRole('button', { name: 'Reopen' }))
    expect((await screen.findByRole('alert')).textContent).toBe('3A already has a live lesson')
    await user.click(screen.getByRole('button', { name: 'Reopen' }))
    await until(() => { expect(screen.queryByText('This lesson has ended')).toBeNull() })
  })
})

describe('RunPage projector', () => {
  it('opens the presenter view in a new window', async () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null)
    mount()
    await ready()
    await userEvent.setup().click(screen.getByRole('button', { name: 'Open projector view' }))
    // no noopener on purpose: the window inherits sessionStorage, which keeps it signed in
    expect(open).toHaveBeenCalledWith('/teacher/runs/9/present', '_blank')
  })
})

describe('RunPage dashboard', () => {
  it('shows the live dashboard the poll brings', async () => {
    mount({
      dashboard: {
        students: [{ id: 1, name: 'Aisha', online: true, view_step: 1, done: false, stuck: false, steps: { '12': { status: 'opened', progress: null, score: null, max: null, seconds: 0 } }, notes: null }],
        steps: [{ id: 12, position: 1, type: 'slides', title: 'Explore', summary: { viewed: 1, of: 1 } }],
        online: 1, of: 1, notes: null,
      },
    })
    await ready()
    expect(await screen.findByText('1 of 1 online')).toBeInTheDocument()
    expect(screen.getByRole('table', { name: 'Students' })).toBeInTheDocument()
    expect(screen.getByText('Aisha')).toBeInTheDocument()
  })
})

describe('RunPage releasing answers', () => {
  it('has no Release button when the lesson has no handout', async () => {
    mount()
    await ready()
    expect(screen.queryByRole('button', { name: 'Release answers' })).toBeNull()
    expect(screen.queryByText('Answers released')).toBeNull()
  })

  it('goes through the confirm dialog, posts, and shows "Answers released"', async () => {
    const world = mount({ run: runOf({ handout: { version: 1 } }) })
    await ready()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Release answers' }))
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByText('Release the answers?')).toBeInTheDocument()
    expect(within(dialog).getByText('Students will see which answers are right, and their notes become read-only.')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(posted(world, '/release')).toHaveLength(0)
    await user.click(screen.getByRole('button', { name: 'Release answers' }))
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Release' }))
    expect(await screen.findByText('Answers released')).toBeInTheDocument()
    expect(posted(world, '/release')).toHaveLength(1)
    expect(screen.queryByRole('button', { name: 'Release answers' })).toBeNull()
  })

  it('shows "Answers released" and no button when already released', async () => {
    mount({ run: runOf({ handout: { version: 1 }, answers_released: true }) })
    await ready()
    expect(screen.getByText('Answers released')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Release answers' })).toBeNull()
  })

  it('Details opens the notes by blank', async () => {
    mount({
      run: runOf({ handout: { version: 1 } }),
      dashboard: {
        students: [{ id: 1, name: 'Aisha', online: true, view_step: 1, done: false, stuck: false, steps: {}, notes: { filled: 1, correct: 0 } }],
        steps: [], online: 1, of: 1, notes: { blanks: 2, filled_pct: 10, right_pct: 20 },
      },
      detail: { released: false, blanks: [{ id: 1, number: 3, section: 'S', answers: ['for'], filled: 5, correct: 2, right_pct: 40,
        top_wrong: { value: 'while', names: ['Ana', 'Ben'] } }] },
    })
    await ready()
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Details' }))
    expect(await screen.findByText('Blank 3 · 40% right · most common wrong: "while" (Ana, Ben)')).toBeInTheDocument()
  })
})
