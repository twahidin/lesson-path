import { act } from '@testing-library/react'
import { http, HttpResponse } from 'msw'
import type { Dashboard, RunSnapshot, Step } from '../lib/types'
import type { RunNotesDetail } from '../features/handout/types'
import { ORIGIN, server } from './msw'

export const slides = [1, 2, 3, 4, 5, 6].map((n) => ({ image: `/api/files/img${n}`, thumb: `/api/files/t${n}` }))
export const steps: Step[] = [
  { id: 11, position: 1, type: 'slides', title: 'Intro', settings: { first: 1, last: 1 } },
  { id: 12, position: 2, type: 'slides', title: 'Explore', settings: { first: 2, last: 3 } },
  { id: 13, position: 3, type: 'slides', title: 'Practise', settings: { first: 4, last: 5 } },
  { id: 14, position: 4, type: 'slides', title: 'Wrap up', settings: { first: 6, last: 6 } },
]
export const runOf = (over: Partial<RunSnapshot> = {}): RunSnapshot => ({
  id: 9, rev: 0, status: 'live', title: 'Photosynthesis', current_step: 1,
  current_slide: 1, stretch: null, timer: null, steps, slides, handout: null, answers_released: false,
  ...over,
})
export const dashboardOf = (): Dashboard => ({ students: [], steps: [], online: 0, of: 0, notes: null })

export interface Call { method: string; path: string; body: unknown }

export interface RunWorld {
  run: RunSnapshot
  notes: { position: number; notes: string }[]
  calls: Call[]
  /** A refusal for the next write to a path suffix (for example '/move'), once. */
  refuse: { suffix: string; status: number; detail: string } | null
  /** Milliseconds every write waits before answering. */
  delayMs: number
  liveRevs: number[]
  /** /live leaves the run out, so only a write's own answer can change what the page shows. */
  muteLive: boolean
  /** The next this-many /notes reads fail with a 500. */
  notesFail: number
  /** What /live answers as the dashboard. */
  dashboard: Dashboard
  /** What GET /handout answers (the per-blank notes). */
  detail: RunNotesDetail
}

/** The server's side of a run: /live, /notes and every write. A write bumps the rev and
 *  answers `{run}` like the real routes. `change` stands for a teacher's other window. */
export function serveRun(over: Partial<RunWorld> = {}): RunWorld {
  const world: RunWorld = {
    run: runOf(),
    notes: slides.map((_, i) => ({ position: i + 1, notes: `Notes ${i + 1}` })),
    calls: [], refuse: null, delayMs: 0, liveRevs: [], muteLive: false, notesFail: 0,
    dashboard: dashboardOf(), detail: { released: false, blanks: [] }, ...over,
  }
  const bump = (patch: Partial<RunSnapshot>) => { world.run = { ...world.run, ...patch, rev: world.run.rev + 1 } }
  const write = (suffix: string, method: 'post' | 'delete', apply: (b: any) => void) =>
    server.use(http[method](`${ORIGIN}/api/teacher/runs/9${suffix}`, async ({ request }) => {
      let body: unknown = null
      try { body = await request.json() } catch { /* DELETE has none */ }
      world.calls.push({ method: method.toUpperCase(), path: suffix, body })
      if (world.delayMs) await new Promise((r) => setTimeout(r, world.delayMs))
      if (world.refuse?.suffix === suffix) {
        const { status, detail } = world.refuse
        world.refuse = null
        return HttpResponse.json({ detail }, { status })
      }
      apply(body)
      return HttpResponse.json({ run: world.run })
    }))
  server.use(
    http.get(`${ORIGIN}/api/teacher/runs/9/live`, ({ request }) => {
      const rev = Number(new URL(request.url).searchParams.get('rev'))
      world.liveRevs.push(rev)
      return HttpResponse.json({
        server_time: new Date().toISOString(),
        ...(rev !== world.run.rev && !world.muteLive ? { run: world.run } : {}),
        dashboard: world.dashboard,
      })
    }),
    http.get(`${ORIGIN}/api/teacher/runs/9/handout`, () => {
      world.calls.push({ method: 'GET', path: '/handout', body: null })
      return HttpResponse.json(world.detail)
    }),
    http.get(`${ORIGIN}/api/teacher/runs/9/notes`, () => {
      world.calls.push({ method: 'GET', path: '/notes', body: null })
      if (world.notesFail > 0) {
        world.notesFail -= 1
        return HttpResponse.json({ detail: 'boom' }, { status: 500 })
      }
      return HttpResponse.json(world.notes)
    }),
  )
  write('/move', 'post', (b) => bump({ current_slide: world.run.current_slide + (b.direction === 'next' ? 1 : -1) }))
  write('/goto', 'post', (b) => bump({ current_step: b.step, current_slide: b.slide ?? world.run.current_slide }))
  write('/stretch', 'post', (b) => bump({ stretch: { first: b.first, last: b.last } }))
  write('/stretch/close', 'post', (b) => bump({ stretch: null, current_step: b.to ?? world.run.current_step }))
  write('/timer', 'post', (b) => bump({ timer: { ends_at: new Date(Date.now() + b.seconds * 1000).toISOString(), label: '' } }))
  write('/timer/extend', 'post', () => bump({}))
  write('/timer', 'delete', () => bump({ timer: null }))
  write('/end', 'post', () => bump({ status: 'ended' }))
  write('/release', 'post', () => bump({ answers_released: true }))
  write('/reopen', 'post', () => bump({ status: 'live' }))
  return world
}

/** Change the run behind the console's back, as a second window would. */
export const change = (world: RunWorld, patch: Partial<RunSnapshot>) => {
  world.run = { ...world.run, ...patch, rev: world.run.rev + 1 }
}

// Under fake timers testing-library's findBy* would wait on the faked setTimeout and hang, so
// tests that fake the poll's clock wait on the real one, captured before any fake is installed.
const realSetTimeout = globalThis.setTimeout
export const until = async (check: () => void) => {
  for (let i = 0; ; i += 1) {
    try { check(); return } catch (e) { if (i > 200) throw e }
    await act(async () => { await new Promise((r) => realSetTimeout(r, 10)) })
  }
}
