import { act, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { onUnauthorized, setStudentToken, setTeacherToken } from '../lib/auth'
import { RequireAuth } from './RequireAuth'

function mount(scope: 'student' | 'teacher') {
  return render(
    <MemoryRouter initialEntries={['/private']}>
      <Routes>
        <Route path="/" element={<p>sign-in page</p>} />
        <Route path="/teacher/login" element={<p>login page</p>} />
        <Route path="/private" element={<RequireAuth scope={scope}><p>secret</p></RequireAuth>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('RequireAuth', () => {
  it('shows its children while the scope holds a token', () => {
    setStudentToken('s')
    mount('student')
    expect(screen.getByText('secret')).toBeTruthy()
  })

  it('sends a student with no token to the sign-in page', () => {
    setTeacherToken('t') // the other scope's token does not count
    mount('student')
    expect(screen.getByText('sign-in page')).toBeTruthy()
  })

  it('sends a teacher with no token to the login page', () => {
    setStudentToken('s')
    mount('teacher')
    expect(screen.getByText('login page')).toBeTruthy()
  })

  it('redirects on a matching tlp:unauthorized and ignores the other scope', () => {
    setStudentToken('s')
    setTeacherToken('t')
    mount('student')
    act(() => onUnauthorized('teacher'))
    expect(screen.getByText('secret')).toBeTruthy()
    act(() => onUnauthorized('student'))
    expect(screen.queryByText('secret')).toBeNull()
    expect(screen.getByText('sign-in page')).toBeTruthy()
  })
})
