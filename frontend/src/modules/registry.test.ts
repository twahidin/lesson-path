import { describe, expect, it } from 'vitest'
import { lessonDetail } from '../test/fixtures'
import { MODULES } from './registry'

describe('MODULES', () => {
  it('has an entry for every type the server lists', () => {
    expect(lessonDetail.module_types.map((m) => m.type)).toEqual(['slides', 'interactive'])
    for (const { type, label } of lessonDetail.module_types) {
      const mod = (MODULES as Record<string, { label: string } | undefined>)[type]
      expect(mod, `no MODULES entry for ${type}`).toBeDefined()
      expect(mod?.label).toBe(label)
    }
  })

  it('each module words its own dashboard summary, and words nothing it does not recognise', () => {
    expect(MODULES.slides.summaryText({ viewed: 3, of: 5 })).toBe('3 of 5 viewed')
    expect(MODULES.slides.summaryText({ done: 3, of: 5 })).toBe('')
    expect(MODULES.interactive.summaryText({ done: 2, of: 5, mean_score_pct: 64 })).toBe('2 of 5 done · mean score 64%')
    expect(MODULES.interactive.summaryText({ done: 2, of: 5, mean_score_pct: null })).toBe('2 of 5 done')
    expect(MODULES.interactive.summaryText({ viewed: 3, of: 5 })).toBe('')
  })

  it('the interactive has its own dashboard cell; slides use the plain status words', () => {
    expect(MODULES.interactive.Cell).toBeDefined()
    expect(MODULES.slides.Cell).toBeUndefined()
  })
})
