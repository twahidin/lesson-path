import { describe, expect, it } from 'vitest'
import { lessonDetail } from '../test/fixtures'
import { MODULES } from './registry'

describe('MODULES', () => {
  it('has an entry for every type the server lists', () => {
    expect(lessonDetail.module_types.length).toBeGreaterThan(0)
    for (const { type, label } of lessonDetail.module_types) {
      const mod = (MODULES as Record<string, { label: string } | undefined>)[type]
      expect(mod, `no MODULES entry for ${type}`).toBeDefined()
      expect(mod?.label).toBe(label)
    }
  })
})
