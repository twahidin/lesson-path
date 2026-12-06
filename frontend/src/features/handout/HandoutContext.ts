import { createContext } from 'react'
import type { HandoutState } from './useHandout'

/** The live run's handout, held once by the student's `Lesson` (`useHandout`), so the slides view
 *  and the Notes panel share one copy, one set of drafts and one save queue. Null outside a lesson. */
export const HandoutContext = createContext<HandoutState | null>(null)
