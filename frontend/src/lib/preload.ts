import { useEffect, useRef } from 'react'
import { BASE } from './api'
import type { RunSnapshot } from './types'

/** Warms the browser's cache with the current slide and the next one, so a slide change does not
 *  wait on the network. Once per (run, current slide): a poll that changes nothing else makes no
 *  request. */
export function usePreloadSlides(run: RunSnapshot | null): void {
  const done = useRef<string | null>(null)
  const runId = run?.id
  const current = run?.current_slide
  const slides = run?.slides
  useEffect(() => {
    if (runId === undefined || current === undefined || !slides) return
    const key = `${runId}:${current}`
    if (done.current === key) return
    done.current = key
    for (const slide of [slides[current], slides[current + 1]]) {
      if (slide) new Image().src = `${BASE}${slide.image}`
    }
  }, [runId, current, slides])
}
