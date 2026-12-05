import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import type { ClassDetail, StudentRow } from '../../lib/types'
import { ORIGIN, server } from '../../test/msw'
import ClassPage from './ClassPage'

const student = (id: number, name: string, extra: Partial<StudentRow> = {}): StudentRow => ({
  id, name, student_ref: '', pin: '1111', locked_until: null, locked: false, ...extra,
})

function serve(initial: StudentRow[]) {
  const state: ClassDetail = { id: 7, name: '3A', code: 'K7M2PQ', students: initial }
  server.use(http.get(`${ORIGIN}/api/teacher/classes/7`, () => HttpResponse.json(state)))
  return state
}

function mount() {
  return render(
    <MemoryRouter initialEntries={['/teacher/classes/7']}>
      <Routes>
        <Route path="/teacher/classes/:cid" element={<ClassPage />} />
        <Route path="/teacher" element={<p>console home</p>} />
        <Route path="/teacher/classes" element={<p>classes list</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

const pasteRoster = async (user: ReturnType<typeof userEvent.setup>, text: string) => {
  const box = await screen.findByLabelText('Roster')
  await user.click(box)
  await user.paste(text)
  await user.click(screen.getByRole('button', { name: 'Import' }))
}

describe('ClassPage', () => {
  it('shows the class name and code, and the roster hint', async () => {
    serve([])
    mount()
    expect(await screen.findByRole('heading', { name: '3A' })).toBeTruthy()
    expect(screen.getByText('K7M2PQ')).toBeTruthy()
    expect(screen.getByText('Paste names, one per line, or two columns copied from Excel (name, student ID)')).toBeTruthy()
  })

  it('imports a pasted roster and shows the new students', async () => {
    const state = serve([])
    let sent: unknown
    server.use(http.post(`${ORIGIN}/api/teacher/classes/7/roster`, async ({ request }) => {
      sent = await request.json()
      state.students = [student(1, 'Aisha Tan', { pin: '4821', student_ref: 'S01' }), student(2, 'Ben Lim')]
      return HttpResponse.json(state.students, { status: 201 })
    }))
    mount()
    await pasteRoster(userEvent.setup(), 'Aisha Tan\tS01\nBen Lim')
    expect(await screen.findByText('Aisha Tan')).toBeTruthy()
    expect(screen.getByText('Ben Lim')).toBeTruthy()
    expect(screen.getByText('4821')).toBeTruthy()
    expect(sent).toEqual({ text: 'Aisha Tan\tS01\nBen Lim' })
    expect((screen.getByLabelText('Roster') as HTMLTextAreaElement).value).toBe('')
  })

  it('lists each problem on a 422 and keeps the pasted text', async () => {
    serve([])
    server.use(http.post(`${ORIGIN}/api/teacher/classes/7/roster`, () =>
      HttpResponse.json({ detail: { problems: ['Line 1: Aisha is already in this class', 'Line 3: a name is 1 to 40 characters'] } }, { status: 422 })))
    mount()
    await pasteRoster(userEvent.setup(), 'Aisha\nBen\n')
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText('Line 1: Aisha is already in this class')).toBeTruthy()
    expect(within(alert).getByText('Line 3: a name is 1 to 40 characters')).toBeTruthy()
    expect((screen.getByLabelText('Roster') as HTMLTextAreaElement).value).toBe('Aisha\nBen\n')
  })

  it('asks before resetting a PIN, then shows the new one', async () => {
    const state = serve([student(1, 'Aisha Tan', { pin: '1111' })])
    let posted = 0
    server.use(http.post(`${ORIGIN}/api/teacher/classes/7/students/1/pin`, () => {
      posted += 1
      state.students = [student(1, 'Aisha Tan', { pin: '9042' })]
      return HttpResponse.json({ pin: '9042' })
    }))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Reset PIN for Aisha Tan' }))
    expect(posted).toBe(0)
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Reset PIN' }))
    expect(await screen.findAllByText('9042')).not.toHaveLength(0)
    expect(screen.queryByText('1111')).toBeNull()
    expect(posted).toBe(1)
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('does not reset when the confirmation is cancelled', async () => {
    serve([student(1, 'Aisha Tan')])
    let posted = 0
    server.use(http.post(`${ORIGIN}/api/teacher/classes/7/students/1/pin`, () => {
      posted += 1
      return HttpResponse.json({ pin: '0000' })
    }))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Reset PIN for Aisha Tan' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(posted).toBe(0)
  })

  it('shows Locked and an Unlock button only for a student the server says is locked', async () => {
    // Aisha's stored lock has run out (stale locked_until, locked false): not shown as locked.
    serve([
      student(1, 'Aisha Tan', { locked_until: '2020-01-01T00:00:00Z', locked: false }),
      student(2, 'Ben Lim', { locked_until: '2999-01-01T00:00:00Z', locked: true }),
    ])
    mount()
    await screen.findByText('Ben Lim')
    expect(screen.getAllByText('Locked')).toHaveLength(1)
    expect(screen.getAllByRole('button', { name: /^Unlock/ })).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Unlock Ben Lim' })).toBeTruthy()
  })

  it('unlocks a locked student', async () => {
    const state = serve([student(2, 'Ben Lim', { locked_until: '2999-01-01T00:00:00Z', locked: true })])
    let posted = 0
    server.use(http.post(`${ORIGIN}/api/teacher/classes/7/students/2/unlock`, () => {
      posted += 1
      state.students = [student(2, 'Ben Lim')]
      return new HttpResponse(null, { status: 204 })
    }))
    mount()
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Unlock Ben Lim' }))
    await waitFor(() => expect(screen.queryByText('Locked')).toBeNull())
    expect(posted).toBe(1)
  })

  it('adds one student', async () => {
    const state = serve([])
    let sent: unknown
    server.use(http.post(`${ORIGIN}/api/teacher/classes/7/students`, async ({ request }) => {
      sent = await request.json()
      state.students = [student(3, 'Cara Ng', { student_ref: 'S09' })]
      return HttpResponse.json(state.students[0], { status: 201 })
    }))
    mount()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Name'), 'Cara Ng')
    await user.type(screen.getByLabelText('Student ID'), 'S09')
    await user.click(screen.getByRole('button', { name: 'Add student' }))
    expect(await screen.findByText('Cara Ng')).toBeTruthy()
    expect(sent).toEqual({ name: 'Cara Ng', student_ref: 'S09' })
  })

  it('removes a student after confirmation', async () => {
    const state = serve([student(1, 'Aisha Tan')])
    server.use(http.delete(`${ORIGIN}/api/teacher/classes/7/students/1`, () => {
      state.students = []
      return new HttpResponse(null, { status: 204 })
    }))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Remove Aisha Tan' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remove student' }))
    await waitFor(() => expect(screen.queryByText('Aisha Tan')).toBeNull())
  })

  it('renames the class inline', async () => {
    const state = serve([])
    let sent: unknown
    server.use(http.patch(`${ORIGIN}/api/teacher/classes/7`, async ({ request }) => {
      sent = await request.json()
      state.name = '3B'
      return HttpResponse.json({ id: 7, name: '3B' })
    }))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Rename' }))
    const box = screen.getByLabelText('Class name')
    await user.clear(box)
    await user.type(box, '3B')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('heading', { name: '3B' })).toBeTruthy()
    expect(sent).toEqual({ name: '3B' })
  })

  it('says a class name is 1 to 60 characters when the server refuses a rename', async () => {
    serve([])
    server.use(http.patch(`${ORIGIN}/api/teacher/classes/7`, () => HttpResponse.json({ detail: [] }, { status: 422 })))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Rename' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect((await screen.findByRole('alert')).textContent).toBe('A class name is 1 to 60 characters.')
  })

  it('links to the PIN sheet', async () => {
    serve([])
    mount()
    const link = await screen.findByRole('link', { name: 'PIN sheet' })
    expect(link.getAttribute('href')).toBe('/teacher/classes/7/pins')
  })

  const serveList = (live_run_id: number | null) => server.use(
    http.get(`${ORIGIN}/api/teacher/classes`, () => HttpResponse.json(
      [{ id: 7, name: '3A', code: 'K7M2PQ', student_count: 0, live_run_id }])))

  it('says a live lesson ends with the class when there is one, and not otherwise', async () => {
    const user = userEvent.setup()
    serve([])
    serveList(5)
    const first = mount()
    await user.click(await screen.findByRole('button', { name: 'Delete class' }))
    expect(within(screen.getByRole('dialog')).getByText(/Its live lesson will end too\./)).toBeTruthy()
    first.unmount()
    serveList(null)
    mount()
    await user.click(await screen.findByRole('button', { name: 'Delete class' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText(/can't be undone/)).toBeTruthy()
    expect(within(dialog).queryByText(/live lesson/)).toBeNull()
  })

  it('still asks, and covers the case, when the live lesson cannot be checked', async () => {
    serve([])
    server.use(http.get(`${ORIGIN}/api/teacher/classes`, () => HttpResponse.json({ detail: 'x' }, { status: 500 })))
    mount()
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Delete class' }))
    expect(within(screen.getByRole('dialog')).getByText(/If it has a live lesson, that will end too\./)).toBeTruthy()
  })

  it('deletes the class after a confirmation that names it, then returns to the list', async () => {
    serve([])
    serveList(null)
    let deleted = 0
    server.use(http.delete(`${ORIGIN}/api/teacher/classes/7`, () => {
      deleted += 1
      return new HttpResponse(null, { status: 204 })
    }))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Delete class' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByRole('heading').textContent).toContain('3A')
    expect(deleted).toBe(0)
    await user.click(within(dialog).getByRole('button', { name: 'Delete class' }))
    expect(await screen.findByText('classes list')).toBeTruthy()
    expect(deleted).toBe(1)
  })

  it('says so when the class is not found', async () => {
    server.use(http.get(`${ORIGIN}/api/teacher/classes/7`, () => HttpResponse.json({ detail: 'class not found' }, { status: 404 })))
    mount()
    expect((await screen.findByRole('alert')).textContent).toContain("doesn't exist")
  })
})

describe('ClassPage when the refresh after a write fails', () => {
  const STALE = "Saved, but the list couldn't refresh. Reload the page."
  /** The first GET answers; every later one fails. */
  function failReloads(state: ClassDetail) {
    let gets = 0
    server.use(http.get(`${ORIGIN}/api/teacher/classes/7`, () => {
      gets += 1
      return gets === 1 ? HttpResponse.json(state) : HttpResponse.json({ detail: 'boom' }, { status: 500 })
    }))
  }

  it('reset PIN: says saved, keeps the new PIN, never says it failed', async () => {
    failReloads({ id: 7, name: '3A', code: 'K7M2PQ', students: [student(1, 'Aisha Tan')] })
    server.use(http.post(`${ORIGIN}/api/teacher/classes/7/students/1/pin`, () => HttpResponse.json({ pin: '9042' })))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Reset PIN for Aisha Tan' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Reset PIN' }))
    expect(await screen.findByText(STALE)).toBeTruthy()
    expect(screen.getByText('New PIN for Aisha Tan: 9042')).toBeTruthy()
    expect(screen.queryByText(/Couldn't reset/)).toBeNull()
  })

  it('import: says saved and not that the import failed', async () => {
    failReloads({ id: 7, name: '3A', code: 'K7M2PQ', students: [] })
    server.use(http.post(`${ORIGIN}/api/teacher/classes/7/roster`, () => HttpResponse.json([student(1, 'Ben')], { status: 201 })))
    mount()
    await pasteRoster(userEvent.setup(), 'Ben')
    expect(await screen.findByText(STALE)).toBeTruthy()
    expect(screen.queryByText(/Couldn't import/)).toBeNull()
  })

  it('still reports a write that fails as failed', async () => {
    serve([student(1, 'Aisha Tan')])
    server.use(http.post(`${ORIGIN}/api/teacher/classes/7/students/1/pin`, () => HttpResponse.json({ detail: 'x' }, { status: 500 })))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Reset PIN for Aisha Tan' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Reset PIN' }))
    expect(await screen.findByText("Couldn't reset the PIN. Try again.")).toBeTruthy()
    expect(screen.queryByText(/Saved, but/)).toBeNull()
  })
})
