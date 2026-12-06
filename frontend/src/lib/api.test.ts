import { describe, expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import { api, ApiError, request } from './api'
import { getStudentToken, getTeacherToken, setStudentToken, setTeacherToken } from './auth'
import { ORIGIN, recordAll, reply, server } from '../test/msw'

/** An interactive page's own JSON: the `state` a save carries and each event's `data`. The
 *  server stores it as the page gave it and never reads an id from it, so a key inside it names
 *  nothing (and `save(7, {class_id: 1})` is a page saving that object). Only these two places. */
const pageData = (path: string[]) =>
  (path.length === 1 && path[0] === 'state') ||
  (path.length === 3 && path[0] === 'events' && path[2] === 'data')

/** Every key of every object in a parsed JSON body, except inside the page's own data. */
function keysOf(v: unknown, out: string[] = [], path: string[] = []): string[] {
  if (pageData(path)) return out
  if (Array.isArray(v)) v.forEach((x, i) => keysOf(x, out, [...path, String(i)]))
  else if (v && typeof v === 'object') {
    for (const [k, x] of Object.entries(v)) { out.push(k); keysOf(x, out, [...path, k]) }
  }
  return out
}

/** Class, run and student identity come from the token on /api/student/*, never from the caller. */
const ID_KEYS = /(^|[^a-z_])(class_id|run_id|student_id)([^a-z_]|$)/i

describe('api.student', () => {
  it('sends no class, run or student id anywhere', async () => {
    const seen = recordAll()
    setStudentToken('s')
    // Every function is called with stub arguments, a number and an object among them, so a
    // function that spreads or interpolates its arguments puts the id where this can see it.
    // A loop over an empty object checks nothing and passes.
    expect(Object.keys(api.student).length).toBeGreaterThan(0)
    for (const [name, fn] of Object.entries(api.student)) {
      const before = seen.length
      try {
        await (fn as (...a: unknown[]) => Promise<unknown>)(
          7, { class_id: 1, run_id: 2, student_id: 3, step_id: 4, position: 5 }, 'x',
        )
      } catch { /* a stub argument may be the wrong shape; the request is what matters */ }
      expect(seen.length, `${name} made no request, so it was never checked`).toBeGreaterThan(before)
    }
    for (const s of seen) {
      expect(s.path, s.url).toMatch(/^\/api\/student(\/|$)/)
      expect(s.url, s.url).not.toMatch(ID_KEYS)
      expect(Object.keys(s.params), s.url).not.toContainEqual(expect.stringMatching(ID_KEYS))
      expect(keysOf(s.json), s.url).not.toContainEqual(expect.stringMatching(ID_KEYS))
    }
  })

  it('the guard can fail: a function that leaks an id in the body, path or query is caught', async () => {
    const seen = recordAll()
    setStudentToken('s')
    await request('student', 'POST', '/api/student/x', { class_id: 1 })
    await request('student', 'GET', '/api/student/x?run_id=2')
    expect(keysOf(seen[0].json)).toContainEqual(expect.stringMatching(ID_KEYS))
    expect(seen[1].url).toMatch(ID_KEYS)
  })

  it("passes over only the page's own data: a save's top-level state and an event's data", () => {
    const leak = expect.stringMatching(ID_KEYS)
    expect(keysOf({ step_id: 1, state: { class_id: 1 } })).not.toContainEqual(leak)
    expect(keysOf({ events: [{ name: 'a', data: { run_id: 2 } }] })).not.toContainEqual(leak)
    expect(keysOf({ class_id: 1, state: {} })).toContainEqual(leak)
    expect(keysOf({ events: [{ name: 'a', data: 1, student_id: 3 }] })).toContainEqual(leak)
    expect(keysOf({ score: { state: { run_id: 2 } } })).toContainEqual(leak)
    expect(keysOf({ data: { class_id: 1 } })).toContainEqual(leak)
  })
})

describe('api.student calls', () => {
  it('state sends the two revs; move and opened send the position and step id in the body', async () => {
    const seen = recordAll()
    setStudentToken('s')
    await api.student.state({ run_rev: 3, me_rev: -1 })
    await api.student.move(2)
    await api.student.opened(9)
    expect(seen.map((s) => [s.method, s.url, s.json, s.authorization])).toEqual([
      ['GET', '/api/student/state?run_rev=3&me_rev=-1', null, 'Bearer s'],
      ['POST', '/api/student/move', { position: 2 }, 'Bearer s'],
      ['POST', '/api/student/opened', { step_id: 9 }, 'Bearer s'],
    ])
  })

  it('handout reads the handout; saveAnswers posts the tab\'s client with the items, keepalive when asked', async () => {
    const seen = recordAll()
    setStudentToken('s')
    await api.student.handout()
    const items = [{ blank_id: 30, value: 'for', seq: 5 }]
    await api.student.saveAnswers(items)
    await api.student.saveAnswers(items, { keepalive: true })
    const client = sessionStorage.getItem('tlp.client')
    expect(client).toMatch(/^[A-Za-z0-9_-]{8,64}$/)
    expect(seen.map((s) => [s.method, s.url, s.json, s.authorization, s.raw.keepalive])).toEqual([
      ['GET', '/api/student/handout', null, 'Bearer s', false],
      ['POST', '/api/student/handout/answers', { client, answers: items }, 'Bearer s', false],
      ['POST', '/api/student/handout/answers', { client, answers: items }, 'Bearer s', true],
    ])
  })
})

describe('api.student interactive steps', () => {
  it('report, save and load put the step id and their own fields in the body; report passes keepalive', async () => {
    const seen = recordAll()
    setStudentToken('s')
    await api.student.report(9, {
      progress: 0.5, score: { points: 1, max: 2 }, completed: true,
      events: [{ name: 'a', data: { x: 1 } }], dropped: 3, seconds: 30,
    })
    await api.student.report(9, { seconds: 4 }, { keepalive: true })
    await api.student.save(9, { answers: ['90'] })
    await api.student.load(9)
    expect(seen.map((s) => [s.method, s.path, s.json, s.authorization, s.raw.keepalive])).toEqual([
      ['POST', '/api/student/steps/report', {
        step_id: 9, progress: 0.5, score: { points: 1, max: 2 }, completed: true,
        events: [{ name: 'a', data: { x: 1 } }], dropped: 3, seconds: 30,
      }, 'Bearer s', false],
      ['POST', '/api/student/steps/report', { step_id: 9, seconds: 4 }, 'Bearer s', true],
      ['POST', '/api/student/steps/save', { step_id: 9, state: { answers: ['90'] } }, 'Bearer s', false],
      ['POST', '/api/student/steps/load', { step_id: 9 }, 'Bearer s', false],
    ])
  })

  it('report sends only the fields it knows', async () => {
    const seen = recordAll()
    setStudentToken('s')
    await api.student.report(9, { progress: 1, extra: 1, score: { points: 1, max: 1, over: 2 } } as never)
    expect(seen[0].json).toEqual({ step_id: 9, progress: 1, score: { points: 1, max: 1 } })
  })
})

describe('api.teacher', () => {
  it('each call uses the verb, path and body the backend expects', async () => {
    const seen = recordAll()
    setTeacherToken('t')
    await api.teacher.me()
    await api.teacher.accounts.list()
    await api.teacher.accounts.create('ada', 'pw')
    await api.teacher.accounts.delete(5)
    expect(seen.map((s) => [s.method, s.path, s.json])).toEqual([
      ['GET', '/api/teacher/me', null],
      ['GET', '/api/teacher/accounts', null],
      ['POST', '/api/teacher/accounts', { username: 'ada', password: 'pw' }],
      ['DELETE', '/api/teacher/accounts/5', null],
    ])
  })

  it('uploadInteractive posts the file as multipart to the lesson', async () => {
    let got: FormDataEntryValue | null = null
    server.use(http.post(`${ORIGIN}/api/teacher/lessons/7/interactives`, async ({ request }) => {
      got = (await request.formData()).get('file')
      return HttpResponse.json({ file: 'f'.repeat(64), name: 'a.html', size: 5 })
    }))
    setTeacherToken('t')
    const res = await api.teacher.lessons.uploadInteractive(7, new File(['<p>x'], 'a.html', { type: 'text/html' }))
    expect(res).toEqual({ file: 'f'.repeat(64), name: 'a.html', size: 5 })
    expect((got as File | null)?.name).toBe('a.html')
  })

  it('has the namespaces the later tasks fill', () => {
    expect(Object.keys(api).sort()).toEqual(['signin', 'student', 'teacher'])
  })
})

describe('api.signin', () => {
  it('posts the code and ids in the body and sends no Authorization, whatever tokens exist', async () => {
    const seen = recordAll()
    setStudentToken('S')
    setTeacherToken('T')
    await api.signin.lookup('ABC D23')
    await api.signin.signIn('ABC D23', 7, '1234')
    expect(seen.map((s) => [s.method, s.path, s.json, s.authorization])).toEqual([
      ['POST', '/api/signin/class', { code: 'ABC D23' }, null],
      ['POST', '/api/signin', { code: 'ABC D23', student_id: 7, pin: '1234' }, null],
    ])
  })
})

describe('bearer scopes', () => {
  it('attaches the right bearer per scope and never both', async () => {
    const seen = recordAll()
    setStudentToken('S-TOKEN')
    setTeacherToken('T-TOKEN')
    await request('student', 'GET', '/api/student/x')
    await api.teacher.me()
    expect(seen[0].authorization).toBe('Bearer S-TOKEN')
    expect(seen[1].authorization).toBe('Bearer T-TOKEN')
  })

  it('a scope with no token sends no Authorization, even when the other scope has one', async () => {
    const seen = recordAll()
    setTeacherToken('T-TOKEN')
    await request('student', 'GET', '/api/student/x')
    expect(seen[0].authorization).toBeNull()
  })

  it('teacher login sends no Authorization header either', async () => {
    const seen = recordAll()
    setTeacherToken('T-TOKEN')
    await api.teacher.login('joe', 'pw')
    expect(seen[0].method).toBe('POST')
    expect(seen[0].path).toBe('/api/teacher/login')
    expect(seen[0].authorization).toBeNull()
    expect(seen[0].json).toEqual({ username: 'joe', password: 'pw' })
  })
})

describe('401 handling', () => {
  function listen() {
    const heard: unknown[] = []
    const fn = (e: Event) => heard.push((e as CustomEvent).detail)
    window.addEventListener('tlp:unauthorized', fn)
    return { heard, stop: () => window.removeEventListener('tlp:unauthorized', fn) }
  }

  it('a 401 on a student call fires tlp:unauthorized with scope student only', async () => {
    setStudentToken('s')
    setTeacherToken('t')
    reply('get', '/api/student/x', 401, { detail: 'unauthorized' })
    const { heard, stop } = listen()
    try {
      await expect(request('student', 'GET', '/api/student/x')).rejects.toMatchObject({
        status: 401, detail: 'unauthorized',
      })
      expect(heard).toEqual([{ scope: 'student' }])
      expect(getStudentToken()).toBeNull()
      expect(getTeacherToken()).toBe('t')
    } finally { stop() }
  })

  it('a 401 on a teacher call fires scope teacher only', async () => {
    setStudentToken('s')
    setTeacherToken('t')
    reply('get', '/api/teacher/me', 401, { detail: 'unauthorized' })
    const { heard, stop } = listen()
    try {
      await expect(api.teacher.me()).rejects.toBeInstanceOf(ApiError)
      expect(heard).toEqual([{ scope: 'teacher' }])
      expect(getTeacherToken()).toBeNull()
      expect(getStudentToken()).toBe('s')
    } finally { stop() }
  })

  it('a wrong-password teacher login is an ApiError carrying the server text and keeps the session', async () => {
    // login goes through publicRequest: there is no session to lapse, so it never clears a token.
    setTeacherToken('t')
    reply('post', '/api/teacher/login', 401, { detail: 'invalid credentials' })
    await expect(api.teacher.login('a', 'b')).rejects.toMatchObject({
      status: 401, message: 'invalid credentials',
    })
    expect(getTeacherToken()).toBe('t')
  })
})

describe('errors and responses', () => {
  it('reads a string detail, a validation array, and a missing body', async () => {
    setTeacherToken('t')
    reply('post', '/api/teacher/accounts', 409, { detail: 'that username is taken' })
    await expect(api.teacher.accounts.create('a', 'b')).rejects.toMatchObject({
      status: 409, detail: 'that username is taken', message: 'that username is taken',
    })
    reply('post', '/api/teacher/accounts', 422, {
      detail: [{ loc: ['body', 'username'], msg: 'String should have at least 1 character' }],
    })
    await expect(api.teacher.accounts.create('', 'b')).rejects.toMatchObject({
      status: 422, message: 'username: String should have at least 1 character',
    })
    server.use(http.delete(`${ORIGIN}/api/teacher/accounts/3`, () => new HttpResponse('oops', { status: 500 })))
    await expect(api.teacher.accounts.delete(3)).rejects.toMatchObject({ status: 500, message: 'request failed' })
  })

  it('returns undefined for 204 and parsed JSON otherwise', async () => {
    setTeacherToken('t')
    reply('delete', '/api/teacher/accounts/3', 204)
    await expect(api.teacher.accounts.delete(3)).resolves.toBeUndefined()
    reply('get', '/api/teacher/me', 200, { id: 1, username: 'a', is_admin: true })
    await expect(api.teacher.me()).resolves.toEqual({ id: 1, username: 'a', is_admin: true })
  })
})
