import { useId } from 'react'
import { BASE } from '../../lib/api'
import type { DeckView } from '../../lib/types'
import type { SettingsEditorProps } from '../types'
import { readSlidesSettings } from './settings'

function End({ label, name, value, deck, onChange }: {
  /** The thumbnail's alt prefix. */
  label: string
  /** The input's label, with the step number. */
  name: string
  value: number
  deck: DeckView | null
  onChange(n: number): void
}) {
  const id = useId()
  const slide = deck?.slides.find((s) => s.position === value)
  return (
    <div className="slide-end">
      <label className="field" htmlFor={id}>{name}</label>
      <input
        id={id}
        className="input"
        type="number"
        inputMode="numeric"
        min={1}
        max={deck?.slide_count || undefined}
        value={value || ''}
        onChange={(e) => onChange(Number.parseInt(e.target.value, 10) || 0)}
      />
      {slide && (
        <img className="slide-end-thumb" src={`${BASE}${slide.thumb}`} alt={`${label}: slide ${value}`} />
      )}
    </div>
  )
}

/** The range of the deck this step shows: first and last slide, with the slide at each end. */
export default function SlidesSettingsEditor({ stepNumber, settings, onChange, deck }: SettingsEditorProps) {
  const s = readSlidesSettings(settings)
  return (
    <div className="row slide-range">
      <End label="First slide" name={`Step ${stepNumber} first slide`} value={s.first} deck={deck} onChange={(first) => onChange({ ...s, first })} />
      <End label="Last slide" name={`Step ${stepNumber} last slide`} value={s.last} deck={deck} onChange={(last) => onChange({ ...s, last })} />
    </div>
  )
}
