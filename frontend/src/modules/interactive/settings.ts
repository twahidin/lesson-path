/** Interactive settings, as `backend/app/modules/interactive.py` keeps them: `file`, the stored
 *  page's content hash, and `name`, the uploaded file's name (shown to the teacher). */
export interface InteractiveSettings {
  file: string
  name: string
}

/** The server keeps a name of 1 to 120 characters. */
export const MAX_NAME = 120

export function defaultInteractiveSettings(): InteractiveSettings {
  return { file: '', name: '' }
}

export function readInteractiveSettings(s: unknown): InteractiveSettings {
  const o = (s ?? {}) as Partial<Record<keyof InteractiveSettings, unknown>>
  return {
    file: typeof o.file === 'string' ? o.file : '',
    name: typeof o.name === 'string' ? o.name : '',
  }
}

/** The step's dashboard summary in words: "3 of 5 done", with the class's mean score once anyone
 *  has one. Any other shape says nothing rather than guess. */
export function interactiveSummaryText(summary: Record<string, unknown>): string {
  const { done, of, mean_score_pct: mean } = summary
  if (typeof done !== 'number' || typeof of !== 'number') return ''
  return typeof mean === 'number' ? `${done} of ${of} done · mean score ${mean}%` : `${done} of ${of} done`
}
