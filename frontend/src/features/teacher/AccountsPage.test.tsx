import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ORIGIN, server } from '../../test/msw'
import AccountsPage from './AccountsPage'
import { MeContext } from './me'

const admin = { id: 1, username: 'root', is_admin: true }

const mount = () =>
  render(<MeContext.Provider value={admin}><AccountsPage /></MeContext.Provider>)

describe('AccountsPage backup', () => {
  beforeEach(() => {
    server.use(http.get(`${ORIGIN}/api/teacher/accounts`, () => HttpResponse.json([])))
  })
  afterEach(() => { vi.restoreAllMocks() })

  it('fetches the backup and saves it as a file', async () => {
    server.use(
      http.get(`${ORIGIN}/api/teacher/backup`, () =>
        new HttpResponse('SQLite format 3', { headers: { 'Content-Type': 'application/vnd.sqlite3' } })),
    )
    const create = vi.fn(() => 'blob:backup')
    const revoke = vi.fn()
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Download a backup' }))
    await vi.waitFor(() => expect(click).toHaveBeenCalledTimes(1))
    expect(create).toHaveBeenCalledTimes(1)
    const blob = (create.mock.calls[0] as unknown[])[0] as Blob
    expect(await blob.text()).toBe('SQLite format 3')
    expect(revoke).toHaveBeenCalledWith('blob:backup')
    expect(screen.queryByText('The backup could not be downloaded. Try again.')).toBeNull()
  })

  it('says so when the backup fails', async () => {
    server.use(
      http.get(`${ORIGIN}/api/teacher/backup`, () => HttpResponse.json({ detail: 'boom' }, { status: 500 })),
    )
    const create = vi.fn(() => 'blob:backup')
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() })
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Download a backup' }))
    expect((await screen.findByRole('alert')).textContent).toBe(
      'The backup could not be downloaded. Try again.')
    expect(create).not.toHaveBeenCalled()
  })
})
