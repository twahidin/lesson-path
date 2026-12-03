import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { currentTheme, initTheme, toggleTheme } from './theme'

function osPrefers(dark: boolean) {
  vi.stubGlobal('matchMedia', (q: string) => ({ matches: dark && q.includes('dark'), media: q }))
}

describe('theme', () => {
  beforeEach(() => {
    localStorage.clear()
    delete document.documentElement.dataset.theme
  })
  afterEach(() => vi.unstubAllGlobals())

  it('defaults to the OS preference', () => {
    osPrefers(true)
    expect(initTheme()).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    osPrefers(false)
    expect(initTheme()).toBe('light')
    expect(document.documentElement.dataset.theme).toBe('light')
  })

  it('a saved choice beats the OS preference', () => {
    osPrefers(true)
    localStorage.setItem('tlp.theme', 'light')
    expect(initTheme()).toBe('light')
  })

  it('toggling flips data-theme and persists under tlp.theme', () => {
    osPrefers(false)
    initTheme()
    expect(toggleTheme()).toBe('dark')
    expect(currentTheme()).toBe('dark')
    expect(localStorage.getItem('tlp.theme')).toBe('dark')
    expect(toggleTheme()).toBe('light')
    expect(localStorage.getItem('tlp.theme')).toBe('light')
  })

  it('ignores a corrupt saved value', () => {
    osPrefers(false)
    localStorage.setItem('tlp.theme', 'purple')
    expect(initTheme()).toBe('light')
  })
})
