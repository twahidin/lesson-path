import { describe, expect, it } from 'vitest'
import { clientId, readDraft, writeDraft } from './drafts'
import {
  clearStudentToken, clearTeacherToken, getStudentMe, getStudentToken, getTeacherToken, getToken,
  onUnauthorized, setStudentMe, setStudentToken, setTeacherToken,
} from './auth'

describe('auth tokens', () => {
  it('uses sessionStorage under the tlp keys, never localStorage', () => {
    setStudentToken('s')
    setTeacherToken('t')
    expect(sessionStorage.getItem('tlp.student.token')).toBe('s')
    expect(sessionStorage.getItem('tlp.teacher.token')).toBe('t')
    expect(localStorage.getItem('tlp.student.token')).toBeNull()
    expect(localStorage.getItem('tlp.teacher.token')).toBeNull()
    expect(localStorage.length).toBe(0)
  })

  it('getToken reads the named scope', () => {
    setStudentToken('s')
    setTeacherToken('t')
    expect(getToken('student')).toBe('s')
    expect(getToken('teacher')).toBe('t')
  })

  it('clearing one scope leaves the other', () => {
    setStudentToken('s')
    setTeacherToken('t')
    clearStudentToken()
    expect(getStudentToken()).toBeNull()
    expect(getTeacherToken()).toBe('t')
    setStudentToken('s')
    clearTeacherToken()
    expect(getTeacherToken()).toBeNull()
    expect(getStudentToken()).toBe('s')
  })

  it('keeps who the student is under tlp.student.me and drops it with the token', () => {
    setStudentToken('s')
    setStudentMe({ id: 4, name: 'Sam', className: '7A' })
    expect(sessionStorage.getItem('tlp.student.me')).not.toBeNull()
    expect(getStudentMe()).toEqual({ id: 4, name: 'Sam', className: '7A' })
    clearStudentToken()
    expect(getStudentMe()).toBeNull()
  })

  it('signing a student out clears their drafts but keeps the tab\'s client id; a teacher\'s does not', () => {
    setStudentToken('s')
    writeDraft(9, 30, 'unsaved')
    const client = clientId()
    clearTeacherToken()
    expect(readDraft(9, 30)).toBe('unsaved')
    clearStudentToken()
    expect(readDraft(9, 30)).toBeNull()
    expect(sessionStorage.getItem('tlp.client')).toBe(client)
  })

  it('reads a damaged tlp.student.me as null', () => {
    sessionStorage.setItem('tlp.student.me', '{"id":"x"}')
    expect(getStudentMe()).toBeNull()
    sessionStorage.setItem('tlp.student.me', 'not json')
    expect(getStudentMe()).toBeNull()
  })

  it('onUnauthorized clears only its own scope and announces that scope', () => {
    setStudentToken('s')
    setTeacherToken('t')
    const heard: unknown[] = []
    const listen = (e: Event) => heard.push((e as CustomEvent).detail)
    window.addEventListener('tlp:unauthorized', listen)
    try {
      onUnauthorized('student')
      expect(getStudentToken()).toBeNull()
      expect(getTeacherToken()).toBe('t')
      onUnauthorized('teacher')
      expect(getTeacherToken()).toBeNull()
      expect(heard).toEqual([{ scope: 'student' }, { scope: 'teacher' }])
    } finally {
      window.removeEventListener('tlp:unauthorized', listen)
    }
  })

  it('a missing token reads as null', () => {
    expect(getStudentToken()).toBeNull()
    expect(getTeacherToken()).toBeNull()
  })
})
