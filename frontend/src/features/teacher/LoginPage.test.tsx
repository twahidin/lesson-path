import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { getTeacherToken } from '../../lib/auth'
import { ORIGIN, server } from '../../test/msw'
import LoginPage from './LoginPage'

function mount() {
  return render(
    <MemoryRouter initialEntries={['/teacher/login']}>
      <Routes>
        <Route path="/teacher/login" element={<LoginPage />} />
        <Route path="/teacher" element={<p>console home</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

async function fill(user: ReturnType<typeof userEvent.setup>, name = 'joe', pw = 'hunter2') {
  await user.type(screen.getByLabelText('Username'), name)
  await user.type(screen.getByLabelText('Password'), pw)
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
}

describe('LoginPage', () => {
  it('posts the credentials, stores the token under tlp.teacher.token and opens the console', async () => {
    let body: unknown
    server.use(http.post(`${ORIGIN}/api/teacher/login`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ token: 'teacher-token' })
    }))
    mount()
    await fill(userEvent.setup())
    expect(await screen.findByText('console home')).toBeTruthy()
    expect(body).toEqual({ username: 'joe', password: 'hunter2' })
    expect(sessionStorage.getItem('tlp.teacher.token')).toBe('teacher-token')
    expect(getTeacherToken()).toBe('teacher-token')
  })

  it('says the credentials are wrong on a 401 and stores nothing', async () => {
    server.use(http.post(`${ORIGIN}/api/teacher/login`, () => HttpResponse.json({ detail: 'no' }, { status: 401 })))
    mount()
    await fill(userEvent.setup())
    expect((await screen.findByRole('alert')).textContent).toBe("That username or password isn't right")
    expect(getTeacherToken()).toBeNull()
    expect(screen.queryByText('console home')).toBeNull()
  })

  it('never echoes the password: the field is masked and the text appears nowhere', async () => {
    server.use(http.post(`${ORIGIN}/api/teacher/login`, () => HttpResponse.json({ detail: 'no' }, { status: 401 })))
    mount()
    await fill(userEvent.setup(), 'joe', 'hunter2')
    await screen.findByRole('alert')
    expect(screen.getByLabelText('Password').getAttribute('type')).toBe('password')
    expect(document.body.textContent).not.toContain('hunter2')
  })

  it('disables Sign in until both fields are filled', async () => {
    mount()
    const button = screen.getByRole('button', { name: 'Sign in' }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
    await userEvent.type(screen.getByLabelText('Username'), 'joe')
    expect(button.disabled).toBe(true)
    await userEvent.type(screen.getByLabelText('Password'), 'x')
    await waitFor(() => expect(button.disabled).toBe(false))
  })
})
