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
