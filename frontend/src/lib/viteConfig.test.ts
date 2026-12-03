import type { ConfigEnv, ViteUserConfigFnObject } from 'vitest/config'
import { afterEach, describe, expect, it, vi } from 'vitest'
import config from '../../vite.config'

const factory = config as ViteUserConfigFnObject
const env = (mode: string): ConfigEnv => ({ mode, command: mode === 'production' ? 'build' : 'serve' })

afterEach(() => vi.unstubAllEnvs())

describe('vite.config', () => {
  it('refuses a production build with no VITE_API_BASE', () => {
    vi.stubEnv('VITE_API_BASE', '')
    expect(() => factory(env('production'))).toThrow(/VITE_API_BASE must be set for a production build/)
  })

  it('accepts a production build once VITE_API_BASE is set', () => {
    vi.stubEnv('VITE_API_BASE', 'https://api.example.com')
    expect(() => factory(env('production'))).not.toThrow()
  })

  it('keeps the localhost default for development', () => {
    vi.stubEnv('VITE_API_BASE', '')
    expect(() => factory(env('development'))).not.toThrow()
  })
})
