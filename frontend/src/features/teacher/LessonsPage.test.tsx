import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { ORIGIN, server } from '../../test/msw'
import LessonsPage from './LessonsPage'

const mount = () => render(<MemoryRouter><LessonsPage /></MemoryRouter>)
const row = { id: 7, title: 'Photosynthesis', updated_at: 't', step_count: 2, deck_status: 'ready' }

describe('LessonsPage', () => {
  it('creates a lesson and links to its editor', async () => {
    const rows: object[] = []
    let body: unknown = null
    server.use(
      http.get(`${ORIGIN}/api/teacher/lessons`, () => HttpResponse.json(rows)),
      http.post(`${ORIGIN}/api/teacher/lessons`, async ({ request }) => {
        body = await request.json()
        rows.push(row)
        return HttpResponse.json({ id: 7, title: 'Photosynthesis' }, { status: 201 })
      }),
    )
    mount()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Lesson title'), 'Photosynthesis')
    await user.click(screen.getByRole('button', { name: 'Create lesson' }))
    const link = await screen.findByRole('link', { name: 'Photosynthesis' })
    expect(link.getAttribute('href')).toBe('/teacher/lessons/7')
    expect(body).toEqual({ title: 'Photosynthesis' })
  })

  it('says saved, not failed, when the list will not refresh after a create', async () => {
    let gets = 0
    server.use(
      http.get(`${ORIGIN}/api/teacher/lessons`, () => {
        gets += 1
        return gets === 1 ? HttpResponse.json([]) : HttpResponse.json({ detail: 'boom' }, { status: 500 })
      }),
      http.post(`${ORIGIN}/api/teacher/lessons`, () =>
        HttpResponse.json({ id: 7, title: 'Photosynthesis' }, { status: 201 })),
    )
    mount()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Lesson title'), 'Photosynthesis')
    await user.click(screen.getByRole('button', { name: 'Create lesson' }))
    expect((await screen.findByRole('alert')).textContent).toBe("Saved, but the list couldn't refresh. Reload the page.")
  })
})
