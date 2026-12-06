import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it } from 'vitest'
import type { StudentHandoutData } from '../handout/types'
import { BASE } from '../../lib/api'
import { setStudentMe, setStudentToken } from '../../lib/auth'
import type { MemberSnapshot, RunSnapshot, Step } from '../../lib/types'
import { studentHandout } from '../../test/fixtures'
import { ORIGIN, server } from '../../test/msw'
import StudentApp from './StudentApp'

const slides = [1, 2, 3, 4, 5, 6].map((n) => ({ image: `/api/files/img${n}`, thumb: `/api/files/t${n}` }))
const steps: Step[] = [
  { id: 11, position: 1, type: 'slides', title: 'Intro', settings: { first: 1, last: 1 } },
  { id: 12, position: 2, type: 'slides', title: 'Explore', settings: { first: 2, last: 3 } },
  { id: 13, position: 3, type: 'slides', title: 'Practise', settings: { first: 4, last: 5 } },
  { id: 14, position: 4, type: 'slides', title: 'Wrap up', settings: { first: 6, last: 6 } },
]
const runOf = (over: Partial<RunSnapshot> = {}): RunSnapshot => ({
  id: 1, rev: 0, status: 'live', title: 'Photosynthesis', current_step: 1,
  current_slide: 2, stretch: null, timer: null, steps, slides, handout: null, answers_released: false, ...over,
})
const meOf = (over: Partial<MemberSnapshot> = {}): MemberSnapshot => ({ rev: 0, position: null, bounds: null, opened: [], ...over })

interface World {
  run: RunSnapshot | null
  me: MemberSnapshot
  moves: unknown[]
  opens: unknown[]
  moveStatus: number
  /** Statuses for successive /opened posts; 204 once they run out. */
  openStatuses: number[]
  handout: StudentHandoutData
  /** Bodies of /handout/answers posts. */
  saves: { answers: { blank_id: number; value: string }[] }[]
}

/** Plays the server's side of /state faithfully: `run` and `me` are left out when the rev the
 *  device sent equals the current one. */
function serve(world: World) {
  server.use(
    http.get(`${ORIGIN}/api/student/state`, ({ request }) => {
      const q = new URL(request.url).searchParams
      const body: Record<string, unknown> = {
        server_time: new Date().toISOString(), class_name: '3A', run_id: world.run?.id ?? null,
      }
      if (world.run) {
        if (world.run.rev !== Number(q.get('run_rev'))) body.run = world.run
        if (world.me.rev !== Number(q.get('me_rev'))) body.me = world.me
      }
      return HttpResponse.json(body)
    }),
    http.post(`${ORIGIN}/api/student/move`, async ({ request }) => {
      const b = (await request.json()) as { position: number }
      world.moves.push(b)
      if (world.moveStatus !== 200) {
        return HttpResponse.json({ detail: "Your teacher is leading right now" }, { status: world.moveStatus })
      }
      const { first, last } = world.run!.stretch!  // the server saves the stretch's bounds with it
      world.me = { ...world.me, rev: world.me.rev + 1, position: b.position, bounds: [first, last] }
      return HttpResponse.json({ me: world.me })
    }),
    http.get(`${ORIGIN}/api/student/handout`, () => HttpResponse.json(world.handout)),
    http.post(`${ORIGIN}/api/student/handout/answers`, async ({ request }) => {
      const b = (await request.json()) as World['saves'][number]
      world.saves.push(b)
      return HttpResponse.json({ saved: b.answers.map((a) => a.blank_id), ignored: [] })
    }),
    http.post(`${ORIGIN}/api/student/opened`, async ({ request }) => {
      world.opens.push(await request.json())
      const status = world.openStatuses.shift() ?? 204
      return status === 204
        ? new HttpResponse(null, { status })
        : HttpResponse.json({ detail: 'x' }, { status })
    }),
  )
}

function mount(over: Partial<World> = {}) {
  const world: World = {
    run: runOf(), me: meOf(), moves: [], opens: [], moveStatus: 200, openStatuses: [],
    handout: studentHandout, saves: [], ...over,
  }
  serve(world)
  render(<StudentApp />)
  return world
}

const slideSrc = () => (screen.getByRole('img') as HTMLImageElement).getAttribute('src')

beforeEach(() => {
  setStudentToken('s')
  setStudentMe({ id: 5, name: 'Aisha', className: '3A' })
})

describe('StudentApp: the lesson is not running', () => {
  it('before any lesson, waits for the teacher', async () => {
    mount({ run: null })
    expect(await screen.findByText('Waiting for your teacher to start the lesson')).toBeInTheDocument()
  })

  it('a lesson that was running and is gone reads as ended', async () => {
    const world = mount()
    await screen.findByRole('img')
    world.run = null
    expect(await screen.findByText('The lesson has ended', {}, { timeout: 3000 })).toBeInTheDocument()
    expect(screen.queryByRole('img')).toBeNull()
  })

  it('a new run at the same rev replaces the old one on screen', async () => {
    const world = mount({ run: runOf({ id: 1, rev: 0, title: 'Run A', current_step: 0, current_slide: 0 }) })
    await waitFor(() => expect(slideSrc()).toBe(`${BASE}/api/files/img1`))
    world.run = runOf({ id: 2, rev: 0, title: 'Run B', current_step: 3, current_slide: 5 })
    world.me = meOf()
    await waitFor(() => expect(slideSrc()).toBe(`${BASE}/api/files/img6`), { timeout: 4000 })
    expect(screen.getByRole('heading', { name: 'Wrap up' })).toBeInTheDocument()
  })
})

describe('StudentApp: following the teacher', () => {
  it('shows the current step and its slide, marks earlier steps done and later ones locked', async () => {
    mount()
    await waitFor(() => expect(slideSrc()).toBe(`${BASE}/api/files/img3`))
    expect(screen.getByRole('heading', { name: 'Explore' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Step 1, Intro, done' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Step 2, Explore, current' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Step 3, Practise, locked' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Step 4, Wrap up, locked' })).toBeInTheDocument()
    // no controls to move on: the teacher leads
    expect(screen.queryByRole('button', { name: 'Next' })).toBeNull()
  })

  it('a locked step is not a button and does nothing', async () => {
    const world = mount()
    await screen.findByRole('group', { name: 'Step 3, Practise, locked' })
    expect(screen.queryByRole('button', { name: /Step 3/ })).toBeNull()
    await userEvent.setup().click(screen.getByRole('group', { name: 'Step 3, Practise, locked' }))
    expect(world.moves).toEqual([])
    expect(slideSrc()).toBe(`${BASE}/api/files/img3`)
  })

  it('a student can look back at a finished step, read-only, and return', async () => {
    const user = userEvent.setup()
    const world = mount()
    await user.click(await screen.findByRole('button', { name: 'Step 1, Intro, done' }))
    expect(screen.getByRole('heading', { name: 'Intro' })).toBeInTheDocument()
    expect(slideSrc()).toBe(`${BASE}/api/files/img1`)
    await user.click(screen.getByRole('button', { name: 'Back to the lesson' }))
    expect(screen.getByRole('heading', { name: 'Explore' })).toBeInTheDocument()
    expect(slideSrc()).toBe(`${BASE}/api/files/img3`)
    expect(world.moves).toEqual([])
  })

  it('follows the teacher to the next step without a reload', async () => {
    const world = mount()
    await screen.findByRole('heading', { name: 'Explore' })
    world.run = runOf({ rev: 1, current_step: 2, current_slide: 3 })
    expect(await screen.findByRole('heading', { name: 'Practise' }, { timeout: 3000 })).toBeInTheDocument()
    expect(slideSrc()).toBe(`${BASE}/api/files/img4`)
    expect(screen.getByRole('button', { name: 'Step 2, Explore, done' })).toBeInTheDocument()
  })
})

describe('StudentApp: a stretch', () => {
  const stretch = { first: 1, last: 2 }

  it('starts at the stretch\'s first step and Next posts the next position', async () => {
    const user = userEvent.setup()
    const world = mount({ run: runOf({ stretch }) })
    expect(await screen.findByRole('heading', { name: 'Explore' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Back' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('heading', { name: 'Practise' })).toBeInTheDocument()
    expect(world.moves).toEqual([{ position: 2 }])
    expect(screen.getByRole('button', { name: 'Back' })).toBeEnabled()
  })

  it('Back posts the previous position', async () => {
    const user = userEvent.setup()
    const world = mount({ run: runOf({ stretch }), me: meOf({ rev: 1, position: 2, bounds: [1, 2] }) })
    await screen.findByRole('heading', { name: 'Practise' })
    await user.click(screen.getByRole('button', { name: 'Back' }))
    expect(await screen.findByRole('heading', { name: 'Explore' })).toBeInTheDocument()
    expect(world.moves).toEqual([{ position: 1 }])
  })

  it('Next on the last step of the stretch shows Done, with links to review the stretch', async () => {
    const user = userEvent.setup()
    const world = mount({ run: runOf({ stretch }), me: meOf({ rev: 1, position: 2, bounds: [1, 2] }) })
    await screen.findByRole('heading', { name: 'Practise' })
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('heading', { name: 'Done. Wait for the class.' })).toBeInTheDocument()
    expect(world.moves).toEqual([{ position: 3 }])
    expect(screen.queryByRole('button', { name: 'Next' })).toBeNull()

    await user.click(screen.getByRole('button', { name: 'Review Explore' }))
    expect(screen.getByRole('heading', { name: 'Explore' })).toBeInTheDocument()
    expect(slideSrc()).toBe(`${BASE}/api/files/img2`)
    await user.click(screen.getByRole('button', { name: 'Back to the lesson' }))
    expect(screen.getByRole('heading', { name: 'Done. Wait for the class.' })).toBeInTheDocument()
    expect(world.moves).toEqual([{ position: 3 }])
  })

  it('open steps are buttons that move there; steps past the stretch are locked', async () => {
    const user = userEvent.setup()
    const world = mount({ run: runOf({ stretch }) })
    await screen.findByRole('heading', { name: 'Explore' })
    expect(screen.getByRole('button', { name: 'Step 1, Intro, done' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Step 4, Wrap up, locked' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Step 3, Practise' }))
    expect(await screen.findByRole('heading', { name: 'Practise' })).toBeInTheDocument()
    expect(world.moves).toEqual([{ position: 2 }])
  })

  it('the page a student is on in a step resets when they change steps', async () => {
    const user = userEvent.setup()
    mount({ run: runOf({ stretch }) })
    await screen.findByRole('heading', { name: 'Explore' })
    await user.click(screen.getByRole('button', { name: 'Next slide' }))
    expect(slideSrc()).toBe(`${BASE}/api/files/img3`)
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await screen.findByRole('heading', { name: 'Practise' })
    expect(slideSrc()).toBe(`${BASE}/api/files/img4`)
  })

  it('a refused move says why and keeps the student where they are', async () => {
    const user = userEvent.setup()
    mount({ run: runOf({ stretch }), moveStatus: 409 })
    await screen.findByRole('heading', { name: 'Explore' })
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Your teacher is leading right now')
    expect(screen.getByRole('heading', { name: 'Explore' })).toBeInTheDocument()
  })

  it('the teacher ending the stretch returns the student to the teacher\'s step', async () => {
    const world = mount({ run: runOf({ stretch }), me: meOf({ rev: 1, position: 2, bounds: [1, 2] }) })
    await screen.findByRole('heading', { name: 'Practise' })
    world.run = runOf({ rev: 1, stretch: null, current_step: 3, current_slide: 5 })
    expect(await screen.findByRole('heading', { name: 'Wrap up' }, { timeout: 3000 })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Next' })).toBeNull()
  })
})

describe('StudentApp: the class view changes under a reviewing student', () => {
  const stretch = { first: 1, last: 2 }

  it('a student reviewing a done stretch step is brought back when the stretch closes', async () => {
    const user = userEvent.setup()
    const world = mount({ run: runOf({ stretch }), me: meOf({ rev: 1, position: 3, bounds: [1, 2] }) })
    await user.click(await screen.findByRole('button', { name: 'Review Explore' }))
    expect(screen.getByRole('heading', { name: 'Explore' })).toBeInTheDocument()
    world.run = runOf({ rev: 1, stretch: null, current_step: 3, current_slide: 5 })
    expect(await screen.findByRole('heading', { name: 'Wrap up' }, { timeout: 3000 })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Back to the lesson' })).toBeNull()
  })

  it('a student reviewing while following is brought to the step the teacher moves to', async () => {
    const user = userEvent.setup()
    const world = mount()
    await user.click(await screen.findByRole('button', { name: 'Step 1, Intro, done' }))
    expect(screen.getByRole('heading', { name: 'Intro' })).toBeInTheDocument()
    world.run = runOf({ rev: 1, current_step: 2, current_slide: 3 })
    expect(await screen.findByRole('heading', { name: 'Practise' }, { timeout: 3000 })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Back to the lesson' })).toBeNull()
  })

  it('a student reviewing while following is brought back when a stretch opens', async () => {
    const user = userEvent.setup()
    const world = mount()
    await user.click(await screen.findByRole('button', { name: 'Step 1, Intro, done' }))
    world.run = runOf({ rev: 1, stretch: { first: 1, last: 2 } })
    expect(await screen.findByRole('button', { name: 'Next' }, { timeout: 3000 })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Explore' })).toBeInTheDocument()
  })

  it('a slide change within the same step leaves a reviewing student where they are', async () => {
    const user = userEvent.setup()
    const world = mount()
    await user.click(await screen.findByRole('button', { name: 'Step 1, Intro, done' }))
    world.run = runOf({
      rev: 1, current_slide: 3, timer: { ends_at: new Date(Date.now() + 60000).toISOString(), label: 'Timer' },
    })
    // the timer only shows once the poll has delivered the new snapshot
    await screen.findByText(/Timer/, {}, { timeout: 3000 })
    expect(screen.getByRole('heading', { name: 'Intro' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Back to the lesson' })).toBeInTheDocument()
  })

  it('a refused-move message goes when the class view changes', async () => {
    const user = userEvent.setup()
    const world = mount({ run: runOf({ stretch }), moveStatus: 409 })
    await screen.findByRole('heading', { name: 'Explore' })
    await user.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    world.run = runOf({ rev: 1, stretch: null, current_step: 3, current_slide: 5 })
    await screen.findByRole('heading', { name: 'Wrap up' }, { timeout: 3000 })
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('the teacher moving the class is announced and does not take focus from a reviewing student', async () => {
    const user = userEvent.setup()
    const world = mount()
    await user.click(await screen.findByRole('button', { name: 'Step 1, Intro, done' }))
    const live = document.querySelector('[aria-live="polite"]')!
    ;(document.activeElement as HTMLElement).blur() // the student's own review click focused the heading
    world.run = runOf({ rev: 1, current_step: 2, current_slide: 3 })
    await waitFor(() => expect(live).toHaveTextContent('Practise'), { timeout: 3000 })
    expect(document.activeElement).toBe(document.body)
  })
})

describe('StudentApp: marking steps opened', () => {
  it('posts /opened once for the displayed step, however many polls pass', async () => {
    const world = mount()
    await waitFor(() => expect(world.opens).toEqual([{ step_id: 12 }]))
    await new Promise((r) => setTimeout(r, 2300))
    expect(world.opens).toEqual([{ step_id: 12 }])
  })

  it('skips it when the server already has the step as opened', async () => {
    const world = mount({ me: meOf({ opened: [12] }) })
    await screen.findByRole('heading', { name: 'Explore' })
    await new Promise((r) => setTimeout(r, 300))
    expect(world.opens).toEqual([])
  })

  it('posts again for each new step', async () => {
    const world = mount()
    await waitFor(() => expect(world.opens).toHaveLength(1))
    world.run = runOf({ rev: 1, current_step: 2, current_slide: 3 })
    await waitFor(() => expect(world.opens).toEqual([{ step_id: 12 }, { step_id: 13 }]), { timeout: 3000 })
  })
})

describe('StudentApp: a failed /opened', () => {
  it('is posted again on the next poll after a 500, then stops once it succeeds', async () => {
    const world = mount({ openStatuses: [500] })
    await waitFor(() => expect(world.opens).toHaveLength(2), { timeout: 4000 })
    await new Promise((r) => setTimeout(r, 2300))
    expect(world.opens).toEqual([{ step_id: 12 }, { step_id: 12 }])
  })

  it('is not retried after a 409', async () => {
    const world = mount({ openStatuses: [409] })
    await waitFor(() => expect(world.opens).toHaveLength(1))
    await new Promise((r) => setTimeout(r, 2300))
    expect(world.opens).toHaveLength(1)
  })
})

describe('StudentApp: focus and announcements', () => {
  const stretch = { first: 1, last: 2 }

  it('after Next to Done, focus is on the Done heading', async () => {
    const user = userEvent.setup()
    mount({ run: runOf({ stretch }), me: meOf({ rev: 1, position: 2, bounds: [1, 2] }) })
    await screen.findByRole('heading', { name: 'Practise' })
    await user.click(screen.getByRole('button', { name: 'Next' }))
    const h = await screen.findByRole('heading', { name: 'Done. Wait for the class.' })
    await waitFor(() => expect(document.activeElement).toBe(h))
  })

  it('after Review and Back to the lesson, focus follows the view', async () => {
    const user = userEvent.setup()
    mount({ run: runOf({ stretch }), me: meOf({ rev: 1, position: 3, bounds: [1, 2] }) })
    await user.click(await screen.findByRole('button', { name: 'Review Explore' }))
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('heading', { name: 'Explore' })))
    await user.click(screen.getByRole('button', { name: 'Back to the lesson' }))
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('heading', { name: 'Done. Wait for the class.' })))
  })

  it('a step the teacher moves the class to is announced, and focus is not moved', async () => {
    const world = mount()
    await screen.findByRole('heading', { name: 'Explore' })
    const live = document.querySelector('[aria-live="polite"]')!
    expect(live).toHaveTextContent('Explore')
    world.run = runOf({ rev: 1, current_step: 2, current_slide: 3 })
    await waitFor(() => expect(live).toHaveTextContent('Practise'), { timeout: 3000 })
    expect(document.activeElement).toBe(document.body)
  })
})

describe('StudentApp: the timer and the connection', () => {
  it('shows the timer\'s label and the time left, counted down from the server clock', async () => {
    mount({ run: runOf({ timer: { ends_at: new Date(Date.now() + 90_000).toISOString(), label: 'Task 1' } }) })
    const tile = await screen.findByRole('timer')
    expect(within(tile).getByText('Task 1')).toBeInTheDocument()
    expect(tile).toHaveTextContent(/1:(29|30)/)
  })

  it('says "Time\'s up" at zero and locks nothing', async () => {
    mount({ run: runOf({ stretch: { first: 1, last: 2 }, timer: { ends_at: new Date(Date.now() - 5000).toISOString(), label: 'Task 1' } }) })
    expect(await screen.findByText("Time's up")).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Next' })).toBeEnabled()
  })

  it('shows no timer tile when the run has none', async () => {
    mount()
    await screen.findByRole('img')
    expect(screen.queryByRole('timer')).toBeNull()
  })

  it('says so when the connection is lost', async () => {
    mount()
    await screen.findByRole('img')
    server.use(http.get(`${ORIGIN}/api/student/state`, () => HttpResponse.error()))
    expect(await screen.findByText(/connection/i, {}, { timeout: 6000 })).toBeInTheDocument()
    expect(screen.getByRole('img')).toBeInTheDocument() // the screen stays
  })
})

describe('StudentApp: the handout', () => {
  const vote: Step = { id: 15, position: 5, type: 'vote', title: 'Vote', settings: {} }
  const withVote = [...steps, vote]
  const handout = { version: 1 }

  it('on a step that is not slides, a Notes button in the header opens the notes beside it', async () => {
    const user = userEvent.setup()
    mount({ run: runOf({ steps: withVote, current_step: 4, handout }) })
    await screen.findByRole('heading', { name: 'Vote' })
    const notes = await screen.findByRole('button', { name: 'Notes' })
    expect(notes.closest('header')).not.toBeNull()
    expect(notes).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('complementary')).toBeNull()
    await user.click(notes)
    const panel = screen.getByRole('complementary', { name: 'Notes' })
    expect(notes).toHaveAttribute('aria-expanded', 'true')
    expect(await within(panel).findByRole('textbox', { name: 'Blank 1' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Vote' })).toBeInTheDocument() // the step stays
    await user.click(within(panel).getByRole('button', { name: 'Close notes' }))
    expect(screen.queryByRole('complementary')).toBeNull()
    expect(document.activeElement).toBe(notes)
  })

  it('with no handout there is no Notes button', async () => {
    mount({ run: runOf({ steps: withVote, current_step: 4 }) })
    await screen.findByRole('heading', { name: 'Vote' })
    expect(screen.queryByRole('button', { name: 'Notes' })).toBeNull()
  })

  it('on a slides step the notes are on the page and there is no Notes button', async () => {
    mount({ run: runOf({ handout }) })
    expect(await screen.findByRole('textbox', { name: 'Blank 1' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Show slide' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Notes' })).toBeNull()
  })

  it('the Done screen has a Notes button: the handout can be filled in at any time', async () => {
    mount({ run: runOf({ stretch: { first: 1, last: 2 }, handout }), me: meOf({ rev: 1, position: 3, bounds: [1, 2] }) })
    await screen.findByRole('heading', { name: 'Done. Wait for the class.' })
    expect(await screen.findByRole('button', { name: 'Notes' })).toBeInTheDocument()
  })

  it('a blank being typed in keeps its focus when the teacher moves to the next slides step', async () => {
    const user = userEvent.setup()
    const world = mount({ run: runOf({ handout }) })
    const blank = await screen.findByRole('textbox', { name: 'Blank 1' })
    await user.click(blank)
    await user.keyboard('fo')
    world.run = runOf({ rev: 1, current_step: 2, current_slide: 3, handout })
    await screen.findByRole('heading', { name: 'Practise' }, { timeout: 3000 })
    expect(document.activeElement).toBe(blank)
    expect(blank).toHaveValue('fo')
    await waitFor(() => expect(world.saves.at(-1)?.answers).toEqual([{ blank_id: 30, value: 'fo', seq: expect.any(Number) }]))
  })
})
