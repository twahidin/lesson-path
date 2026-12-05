import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { ORIGIN, server } from '../../test/msw'
import ClassesPage from './ClassesPage'

const mount = () => render(<MemoryRouter><ClassesPage /></MemoryRouter>)

describe('ClassesPage', () => {
  it('creates a class and lists it', async () => {
    const rows: object[] = []
    server.use(
      http.get(`${ORIGIN}/api/teacher/classes`, () => HttpResponse.json(rows)),
      http.post(`${ORIGIN}/api/teacher/classes`, () => {
        rows.push({ id: 1, name: '3A', code: 'K7M2PQ', student_count: 0, live_run_id: null })
        return HttpResponse.json({ id: 1, name: '3A', code: 'K7M2PQ' }, { status: 201 })
      }),
    )
    mount()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Class name'), '3A')
    await user.click(screen.getByRole('button', { name: 'Create class' }))
    expect(await screen.findByRole('link', { name: '3A' })).toBeTruthy()
  })

  it('says saved, not failed, when the list will not refresh after a create', async () => {
    let gets = 0
    server.use(
      http.get(`${ORIGIN}/api/teacher/classes`, () => {
        gets += 1
        return gets === 1 ? HttpResponse.json([]) : HttpResponse.json({ detail: 'boom' }, { status: 500 })
      }),
      http.post(`${ORIGIN}/api/teacher/classes`, () =>
        HttpResponse.json({ id: 1, name: '3A', code: 'K7M2PQ' }, { status: 201 })),
    )
    mount()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Class name'), '3A')
    await user.click(screen.getByRole('button', { name: 'Create class' }))
    expect((await screen.findByRole('alert')).textContent).toBe("Saved, but the list couldn't refresh. Reload the page.")
    expect(screen.queryByText(/Couldn't create/)).toBeNull()
  })

  it('says a class name is 1 to 60 characters when the server refuses one', async () => {
    server.use(
      http.get(`${ORIGIN}/api/teacher/classes`, () => HttpResponse.json([])),
      http.post(`${ORIGIN}/api/teacher/classes`, () => HttpResponse.json({ detail: [] }, { status: 422 })),
    )
    mount()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Class name'), '3A')
    await user.click(screen.getByRole('button', { name: 'Create class' }))
    expect((await screen.findByRole('alert')).textContent).toBe('A class name is 1 to 60 characters.')
  })

  it('links a class with a live lesson to its console, and others to nothing', async () => {
    server.use(http.get(`${ORIGIN}/api/teacher/classes`, () => HttpResponse.json([
      { id: 1, name: '3A', code: 'AAAAAA', student_count: 1, live_run_id: 5 },
      { id: 2, name: '3B', code: 'BBBBBB', student_count: 1, live_run_id: null },
    ])))
    mount()
    const link = await screen.findByRole('link', { name: 'Live lesson' })
    expect(link.getAttribute('href')).toBe('/teacher/runs/5')
    expect(screen.getAllByRole('link', { name: 'Live lesson' })).toHaveLength(1)
  })
})
