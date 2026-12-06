import { ApiError } from '../../lib/api'

/** The words for a refused handout write: 413 is named here (the server's own text for it is
 *  generic), every other refusal carries its own reason in `detail`, and a write that never
 *  reached the server gets `fallback`. */
export function handoutError(e: unknown, fallback: string): string {
  if (e instanceof ApiError) {
    if (e.status === 413) return 'That file is over 20 MB.'
    if (typeof e.detail === 'string') return e.detail
  }
  return fallback
}

export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`
