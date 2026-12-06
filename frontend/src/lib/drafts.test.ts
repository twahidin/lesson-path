import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearDraft, clearDrafts, clientId, nextSeq, readDraft, writeDraft } from './drafts'

afterEach(() => {
  vi.restoreAllMocks()
})

describe('nextSeq', () => {
  it('rises even when the clock stands still, and carries on from the stored one', () => {
    vi.spyOn(Date, 'now').mockReturnValue(5000)
    expect(nextSeq()).toBe(5000)
    expect(nextSeq()).toBe(5001)
    expect(nextSeq()).toBe(5002)
    expect(sessionStorage.getItem('tlp.seq')).toBe('5002')
    // A clock set back (or a reload on a device whose clock was corrected) never lowers it.
    vi.spyOn(Date, 'now').mockReturnValue(10)
    expect(nextSeq()).toBe(5003)
  })

  it('follows the clock when the clock is ahead of the stored one', () => {
    sessionStorage.setItem('tlp.seq', '100')
    vi.spyOn(Date, 'now').mockReturnValue(7000)
    expect(nextSeq()).toBe(7000)
  })
})

describe('drafts', () => {
  it('a draft survives a remount: it is kept in sessionStorage, never localStorage', async () => {
    localStorage.clear()
    writeDraft(9, 30, 'for loop')
    vi.resetModules()
    const again = await import('./drafts')
    expect(again.readDraft(9, 30)).toBe('for loop')
    expect(sessionStorage.getItem('tlp.draft.9.30')).toBe('for loop')
    expect(localStorage.length).toBe(0)
    // keyed by run and blank
    expect(again.readDraft(9, 31)).toBeNull()
    expect(again.readDraft(8, 30)).toBeNull()
  })

  it('an empty draft is a draft (the student cleared the blank)', () => {
    writeDraft(9, 30, '')
    expect(readDraft(9, 30)).toBe('')
  })

  it('clearDraft clears only while the draft still holds that value', () => {
    writeDraft(9, 30, 'fo')
    writeDraft(9, 30, 'for')
    clearDraft(9, 30, 'fo')
    expect(readDraft(9, 30)).toBe('for')
    clearDraft(9, 30, 'for')
    expect(readDraft(9, 30)).toBeNull()
  })
})

describe('clearDrafts', () => {
  it('clears every draft of every run, and keeps the tab\'s client, seq and everything else', () => {
    writeDraft(9, 30, 'a')
    writeDraft(9, 31, 'b')
    writeDraft(8, 30, 'c')
    const client = clientId()
    const seq = nextSeq()
    sessionStorage.setItem('tlp.student.token', 's')
    clearDrafts()
    expect(readDraft(9, 30)).toBeNull()
    expect(readDraft(9, 31)).toBeNull()
    expect(readDraft(8, 30)).toBeNull()
    expect(Object.keys(sessionStorage).filter((k) => k.startsWith('tlp.draft.'))).toEqual([])
    expect(sessionStorage.getItem('tlp.client')).toBe(client)
    expect(sessionStorage.getItem('tlp.seq')).toBe(String(seq))
    expect(sessionStorage.getItem('tlp.student.token')).toBe('s')
  })
})

describe('clientId', () => {
  it('is made once per tab, kept as tlp.client, and fits the server\'s pattern', async () => {
    const id = clientId()
    expect(id).toMatch(/^[A-Za-z0-9_-]{8,64}$/)
    expect(sessionStorage.getItem('tlp.client')).toBe(id)
    expect(clientId()).toBe(id)
    vi.resetModules()
    expect((await import('./drafts')).clientId()).toBe(id)
  })

  it('a new tab gets a new one', () => {
    const first = clientId()
    sessionStorage.clear()
    expect(clientId()).not.toBe(first)
  })

  it('replaces a stored value the server would refuse', () => {
    sessionStorage.setItem('tlp.client', 'bad id!')
    const id = clientId()
    expect(id).toMatch(/^[A-Za-z0-9_-]{8,64}$/)
    expect(sessionStorage.getItem('tlp.client')).toBe(id)
  })
})
