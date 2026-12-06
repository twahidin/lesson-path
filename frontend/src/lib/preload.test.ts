import { renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { BASE } from './api'
import { usePreloadSlides } from './preload'
import { runOf } from '../test/runWorld'

const made: string[] = []
beforeEach(() => {
  made.length = 0
  vi.stubGlobal('Image', class {
    private _src = ''
    get src() { return this._src }
    set src(v: string) { this._src = v; made.push(v) }
  })
})
afterEach(() => { vi.unstubAllGlobals() })

describe('usePreloadSlides', () => {
  it('makes images for the current slide and the next one', () => {
    const run = runOf({ current_slide: 3 })
    renderHook(() => usePreloadSlides(run))
    expect(made).toEqual([`${BASE}${run.slides[3].image}`, `${BASE}${run.slides[4].image}`])
  })

  it('makes none for the same snapshot again, and for a re-render of it', () => {
    const run = runOf({ current_slide: 3 })
    const { rerender } = renderHook(({ r }) => usePreloadSlides(r), { initialProps: { r: run } })
    rerender({ r: { ...run, rev: run.rev + 1 } })
    expect(made).toHaveLength(2)
  })

  it('makes the new pair when the slide moves, and one image on the last slide', () => {
    const { rerender } = renderHook(({ r }) => usePreloadSlides(r), { initialProps: { r: runOf({ current_slide: 3 }) } })
    const last = runOf({ current_slide: 5 })
    rerender({ r: last })
    expect(made.slice(2)).toEqual([`${BASE}${last.slides[5].image}`])
  })

  it('does nothing without a run', () => {
    renderHook(() => usePreloadSlides(null))
    expect(made).toEqual([])
  })
})
