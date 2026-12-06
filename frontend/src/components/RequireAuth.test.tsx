import { act, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { onUnauthorized, setStudentToken, setTeacherToken } from '../lib/auth'
import { renderRoute } from '../test/router'
import { RequireAuth } from './RequireAuth'

function mount(scope: 'student' | 'teacher') {
  return renderRoute(<RequireAuth scope={scope}><p>secret</p></RequireAuth>, {
    path: '/private',
    url: '/private',
    routes: [
      { path: '/', element: <p>sign-in page</p> },
      { path: '/teacher/login', element: <p>login page</p> },
    ],
  })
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
