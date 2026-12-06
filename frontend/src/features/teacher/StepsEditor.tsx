import { Suspense } from 'react'
import { MODULES, isStepType } from '../../modules/registry'
import type { DeckView } from '../../lib/types'

export interface DraftStep {
  /** A client-only React key; the server's id (when the step exists) travels as `id`. */
  key: number
  id?: number
  type: string
  title: string
  settings: unknown
}

interface Props {
  /** The lesson these steps belong to (a step's editor may upload a file to it). */
  lessonId: number
  steps: DraftStep[]
  deck: DeckView | null
  problems: string[]
  moduleTypes: { type: string; label: string }[]
  /** The 422 the server answered: the step's 0-based index and its message. */
  stepError: { index: number; message: string } | null
  dirty: boolean
  saving: boolean
  status: string | null
  error: string | null
  onChange(next: DraftStep[]): void
  onAdd(type: string): void
  onSave(): void
}

/** The ordered steps of a lesson. Nothing is sent until Save; Save sends the whole list. */
export default function StepsEditor(p: Props) {
  const patch = (i: number, change: Partial<DraftStep>) =>
    p.onChange(p.steps.map((s, j) => (j === i ? { ...s, ...change } : s)))
  const move = (i: number, by: -1 | 1) => {
    const next = [...p.steps]
    ;[next[i], next[i + by]] = [next[i + by], next[i]]
    p.onChange(next)
  }
  return (
    <section className="card" aria-labelledby="steps-h">
      <h2 id="steps-h" className="card-title">Steps</h2>
      {p.problems.length > 0 && (
        <div className="warning-band" role="status">
          <strong>Check before you run this lesson</strong>
          <ul>{p.problems.map((m) => <li key={m}>{m}</li>)}</ul>
        </div>
      )}
      {p.steps.length === 0 && <p className="muted">No steps yet. Add one below.</p>}
      <ol className="steps">
        {p.steps.map((s, i) => {
          const mod = isStepType(s.type) ? MODULES[s.type] : null
          return (
            <li key={s.key} className="step" data-step={i}>
              <div className="row">
                <span className="step-num">{i + 1}</span>
                <span className="muted">{mod?.label ?? s.type}</span>
                <label className="field grow">
                  Step {i + 1} title
                  <input
                    className="input"
                    autoComplete="off"
                    value={s.title}
                    onChange={(e) => patch(i, { title: e.target.value })}
                  />
                </label>
                <button
                  type="button"
                  className="btn btn-small"
                  aria-label={`Move step ${i + 1} up`}
                  disabled={i === 0}
                  onClick={() => move(i, -1)}>
                  Move up
                </button>
                <button
                  type="button"
                  className="btn btn-small"
                  aria-label={`Move step ${i + 1} down`}
                  disabled={i === p.steps.length - 1}
                  onClick={() => move(i, 1)}
                >
                  Move down
                </button>
                <button
                  type="button"
                  className="btn btn-small"
                  aria-label={`Remove step ${i + 1}`}
                  onClick={() => p.onChange(p.steps.filter((_, j) => j !== i))}
                >
                  Remove step
                </button>
              </div>
              {mod
                ? (
                  <Suspense fallback={<p className="muted">Loading…</p>}>
                    <mod.SettingsEditor stepNumber={i + 1} lessonId={p.lessonId} settings={s.settings}
                      deck={p.deck} onChange={(settings) => patch(i, { settings })} />
                  </Suspense>
                )
                : <p className="muted">This step type is not available here.</p>}
              {p.stepError?.index === i && <p role="alert" className="error">{p.stepError.message}</p>}
            </li>
          )
        })}
      </ol>
      <div className="row">
        {p.moduleTypes.filter((m) => isStepType(m.type)).map((m) => (
          <button key={m.type} type="button" className="btn" onClick={() => p.onAdd(m.type)}>
            Add {m.label.toLowerCase()} step
          </button>
        ))}
        <button type="button" className="btn btn-primary" disabled={p.saving} onClick={p.onSave}>
          Save steps
        </button>
        {p.dirty && <span className="muted">Unsaved changes</span>}
        {p.status && <span role="status" className="muted">{p.status}</span>}
      </div>
      {p.error && <p role="alert" className="error">{p.error}</p>}
    </section>
  )
}
