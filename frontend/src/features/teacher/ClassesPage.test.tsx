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
        rows.push({ id: 1, name: '3A', code: 'K7M2PQ', student_count: 0 })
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
})
