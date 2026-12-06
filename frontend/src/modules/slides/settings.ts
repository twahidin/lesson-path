import type { DeckView } from '../../lib/types'

/** Slides settings: a 1-based, inclusive range of the lesson's deck. */
export interface SlidesSettings {
  first: number
  last: number
}

export function defaultSlidesSettings(deck: DeckView | null): SlidesSettings {
  return { first: 1, last: Math.max(1, deck?.slide_count ?? 1) }
}

export function readSlidesSettings(s: unknown): SlidesSettings {
  const o = (s ?? {}) as Partial<SlidesSettings>
  return { first: Number(o.first) || 0, last: Number(o.last) || 0 }
}

/** The step's dashboard summary in words: "3 of 5 viewed". Any other shape says nothing rather
 *  than guess. */
export function slidesSummaryText(summary: Record<string, unknown>): string {
  const { viewed, of } = summary
  return typeof viewed === 'number' && typeof of === 'number' ? `${viewed} of ${of} viewed` : ''
}
