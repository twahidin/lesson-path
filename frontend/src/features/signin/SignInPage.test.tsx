import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { getStudentMe, getStudentToken } from '../../lib/auth'
import { readDraft, writeDraft } from '../../lib/drafts'
import { ORIGIN, reply, server } from '../../test/msw'
import { renderRoute } from '../../test/router'
import SignInPage from './SignInPage'

const CLASS = { class_name: '3A', students: [{ id: 11, name: 'Aisha' }, { id: 12, name: 'Ben' }] }

function mount() {
  return renderRoute(<SignInPage />, {
    path: '/', url: '/', routes: [{ path: '/learn', element: <p>learn home</p> }],
  })
}

type User = ReturnType<typeof userEvent.setup>

async function toNames(user: User, code = 'abc d23') {
  await user.type(screen.getByLabelText('Class code'), code)
  await user.click(screen.getByRole('button', { name: 'Continue' }))
}

async function pickAisha(user: User) {
  await toNames(user)
  await user.click(await screen.findByRole('button', { name: 'Aisha' }))
}

async function tap(user: User, pin: string) {
  for (const d of pin) await user.click(screen.getByRole('button', { name: d }))
}

describe('SignInPage', () => {
  it('looks the code up and lists the class names as buttons', async () => {
    let body: unknown
    server.use(http.post(`${ORIGIN}/api/signin/class`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json(CLASS)
    }))
    mount()
    await toNames(userEvent.setup())
    expect(await screen.findByRole('button', { name: 'Aisha' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Ben' })).toBeTruthy()
    expect(screen.getByText('3A')).toBeTruthy()
    expect(body).toEqual({ code: 'abc d23' })
  })

  it('says so when no class has the code', async () => {
    reply('post', '/api/signin/class', 404, { detail: 'No class has that code' })
    mount()
    await toNames(userEvent.setup())
    expect((await screen.findByRole('alert')).textContent).toBe('No class has that code')
    expect(screen.queryByRole('button', { name: 'Aisha' })).toBeNull()
  })

  it('shows a PIN pad with no PIN field; dots count the digits; Back and Clear work', async () => {
    reply('post', '/api/signin/class', 200, CLASS)
    mount()
    const user = userEvent.setup()
    await pickAisha(user)
    expect(screen.getByRole('heading', { name: /Aisha/ })).toBeTruthy()
    expect(document.querySelector('input')).toBeNull()
    for (const d of '0123456789') expect(screen.getByRole('button', { name: d })).toBeTruthy()
    await tap(user, '12')
    expect(screen.getByRole('status').textContent).toContain('2 of 4')
    await user.click(screen.getByRole('button', { name: 'Delete last digit' }))
    expect(screen.getByRole('status').textContent).toContain('1 of 4')
    await user.click(screen.getByRole('button', { name: 'Clear PIN' }))
    expect(screen.getByRole('status').textContent).toContain('0 of 4')
  })

  it('submits on the fourth digit; a right PIN stores the token and me, then opens /learn', async () => {
    reply('post', '/api/signin/class', 200, CLASS)
    let body: unknown
    server.use(http.post(`${ORIGIN}/api/signin`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({ token: 'stu-token', student: { id: 11, name: 'Aisha' }, class_name: '3A' })
    }))
    mount()
    const user = userEvent.setup()
    await pickAisha(user)
    await tap(user, '123')
    expect(body).toBeUndefined()
    await tap(user, '4')
    expect(await screen.findByText('learn home')).toBeTruthy()
    expect(body).toEqual({ code: 'abc d23', student_id: 11, pin: '1234' })
    expect(sessionStorage.getItem('tlp.student.token')).toBe('stu-token')
    expect(getStudentToken()).toBe('stu-token')
    expect(getStudentMe()).toEqual({ id: 11, name: 'Aisha', className: '3A' })
  })

  it('signing in clears the drafts left in the tab, so no one inherits another\'s answers', async () => {
    reply('post', '/api/signin/class', 200, CLASS)
    reply('post', '/api/signin', 200, { token: 'stu-token', student: { id: 11, name: 'Aisha' }, class_name: '3A' })
    // left by whoever used this tab before, unsaved
    writeDraft(9, 30, 'someone else')
    sessionStorage.setItem('tlp.client', 'tab-client-1')
    sessionStorage.setItem('tlp.seq', '500')
    mount()
    const user = userEvent.setup()
    await pickAisha(user)
    await tap(user, '1234')
    expect(await screen.findByText('learn home')).toBeTruthy()
    expect(readDraft(9, 30)).toBeNull()
    expect(sessionStorage.getItem('tlp.client')).toBe('tab-client-1')
    expect(sessionStorage.getItem('tlp.seq')).toBe('500')
  })

  it('a refused PIN leaves the drafts alone', async () => {
    reply('post', '/api/signin/class', 200, CLASS)
    reply('post', '/api/signin', 401, { detail: "That PIN isn't right", tries_left: 3 })
    writeDraft(9, 30, 'kept')
    mount()
    const user = userEvent.setup()
    await pickAisha(user)
    await tap(user, '1234')
    await screen.findByRole('alert')
    expect(readDraft(9, 30)).toBe('kept')
  })

  it('a 401 shows the message and the tries left, clears the dots and stores nothing', async () => {
    reply('post', '/api/signin/class', 200, CLASS)
    reply('post', '/api/signin', 401, { detail: "That PIN isn't right", tries_left: 3 })
    mount()
    const user = userEvent.setup()
    await pickAisha(user)
    await tap(user, '1234')
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain("That PIN isn't right")
    expect(alert.textContent).toContain('3 tries left')
    expect(screen.getByRole('status').textContent).toContain('0 of 4')
    expect(getStudentToken()).toBeNull()
    expect(screen.queryByText('learn home')).toBeNull()
  })

  it('says "1 try left" in the singular', async () => {
    reply('post', '/api/signin/class', 200, CLASS)
    reply('post', '/api/signin', 401, { detail: "That PIN isn't right", tries_left: 1 })
    mount()
    const user = userEvent.setup()
    await pickAisha(user)
    await tap(user, '1234')
    expect((await screen.findByRole('alert')).textContent).toContain('1 try left')
  })

  it('a 423 shows the lock message', async () => {
    reply('post', '/api/signin/class', 200, CLASS)
    reply('post', '/api/signin', 423, {
      detail: 'Too many tries. Ask your teacher to unlock you, or wait 5 minutes.', until: 'x',
    })
    mount()
    const user = userEvent.setup()
    await pickAisha(user)
    await tap(user, '1234')
    expect((await screen.findByRole('alert')).textContent).toBe(
      'Too many tries. Ask your teacher to unlock you, or wait 5 minutes.',
    )
    expect(getStudentToken()).toBeNull()
  })

  it('"Not you?" goes back to the names', async () => {
    reply('post', '/api/signin/class', 200, CLASS)
    mount()
    const user = userEvent.setup()
    await pickAisha(user)
    await user.click(screen.getByRole('button', { name: 'Not you?' }))
    expect(screen.getByRole('button', { name: 'Ben' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Clear PIN' })).toBeNull()
  })
})
