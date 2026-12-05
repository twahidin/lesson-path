import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { lessonDetail } from '../../test/fixtures'
import { ORIGIN, server } from '../../test/msw'
import LessonEditor from './LessonEditor'
import LiveNow from './LiveNow'

const classes = [
  { id: 1, name: '3A', code: 'AAAAAA', student_count: 2, live_run_id: null },
  { id: 2, name: '3B', code: 'BBBBBB', student_count: 2, live_run_id: null },
]

function mountEditor() {
  server.use(
    http.get(`${ORIGIN}/api/teacher/lessons/7`, () => HttpResponse.json(lessonDetail)),
    http.get(`${ORIGIN}/api/teacher/classes`, () => HttpResponse.json(classes)),
  )
  render(
    <MemoryRouter initialEntries={['/teacher/lessons/7']}>
      <Routes>
        <Route path="/teacher/lessons/:lid" element={<LessonEditor />} />
        <Route path="/teacher/runs/:rid" element={<p>run console</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('Start with a class', () => {
  it('posts the lesson and the picked class, then opens the run console', async () => {
    let sent: unknown
    server.use(http.post(`${ORIGIN}/api/teacher/runs`, async ({ request }) => {
      sent = await request.json()
      return HttpResponse.json({ id: 42 }, { status: 201 })
    }))
    mountEditor()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Start with a class' }))
    await user.selectOptions(await screen.findByLabelText('Class'), '2')
    await user.click(screen.getByRole('button', { name: 'Start lesson' }))
    expect(await screen.findByText('run console')).toBeInTheDocument()
    expect(sent).toEqual({ lesson_id: 7, class_id: 2 })
  })

  it('shows a 409 in the server\'s words and stays', async () => {
    server.use(http.post(`${ORIGIN}/api/teacher/runs`, () =>
      HttpResponse.json({ detail: '3A already has a live lesson' }, { status: 409 })))
    mountEditor()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Start with a class' }))
    await screen.findByLabelText('Class')
    await user.click(screen.getByRole('button', { name: 'Start lesson' }))
    expect((await screen.findByRole('alert')).textContent).toBe('3A already has a live lesson')
    expect(screen.queryByText('run console')).toBeNull()
  })
})

describe('Live now', () => {
  it('lists each live lesson as a link to its console', async () => {
    server.use(http.get(`${ORIGIN}/api/teacher/runs`, ({ request }) => {
      expect(new URL(request.url).searchParams.get('live')).toBe('1')
      return HttpResponse.json([{ id: 5, lesson_id: 7, lesson_title: 'Photosynthesis', class_id: 1, class_name: '3A', started_at: 'x' }])
    }))
    render(<MemoryRouter><LiveNow /></MemoryRouter>)
    const link = await screen.findByRole('link', { name: 'Photosynthesis · 3A' })
    expect(link.getAttribute('href')).toBe('/teacher/runs/5')
  })

  it('shows nothing when no lesson is live', async () => {
    server.use(http.get(`${ORIGIN}/api/teacher/runs`, () => HttpResponse.json([])))
    const { container } = render(<MemoryRouter><LiveNow /></MemoryRouter>)
    await new Promise((r) => setTimeout(r, 50))
    expect(container.textContent).toBe('')
  })
})
