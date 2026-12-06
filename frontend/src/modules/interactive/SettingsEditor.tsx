import { useEffect, useId, useRef, useState } from 'react'
import InteractiveFrame from '../../components/InteractiveFrame'
import { api, ApiError } from '../../lib/api'
import type { SettingsEditorProps } from '../types'
import { AI_PARAGRAPH, STARTER_HTML } from './authoring'
import { MAX_NAME, readInteractiveSettings } from './settings'

/** A file's size as a teacher reads it. */
function sizeText(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/** Saves the starter file the way the browser saves any download. */
function downloadStarter() {
  const url = URL.createObjectURL(new Blob([STARTER_HTML], { type: 'text/html' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'interactive-starter.html'
  link.click()
  URL.revokeObjectURL(url)
}

/** The step's page: upload one HTML file to the lesson, try it as a student would (nothing it
 *  does is kept), and, for writing one, the paragraph to give an AI and a starter file. Each
 *  control's name carries the step number, since a lesson may have several of these. */
export default function SettingsEditor({ stepNumber, lessonId, settings, onChange }: SettingsEditorProps) {
  const s = readInteractiveSettings(settings)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // The size is known only for a file uploaded here: the step keeps just `file` and `name`.
  const [uploaded, setUploaded] = useState<{ file: string; size: number } | null>(null)
  const [trying, setTrying] = useState(false)
  const [howTo, setHowTo] = useState(false)
  const [copy, setCopy] = useState<'copied' | 'failed' | null>(null)
  // A re-selected file is a new change event only if the input was cleared first.
  const [inputKey, setInputKey] = useState(0)
  const tryId = useId()
  const howToId = useId()
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => { alive.current = false }
  }, [])
  const step = <span className="visually-hidden">, step {stepNumber}</span>

  async function upload(file: File) {
    setBusy(true)
    setError(null)
    try {
      const res = await api.teacher.lessons.uploadInteractive(lessonId, file)
      if (!alive.current) return
      setUploaded({ file: res.file, size: res.size })
      onChange({ file: res.file, name: res.name.trim().slice(0, MAX_NAME) })
    } catch (e) {
      if (alive.current) {
        setError(e instanceof ApiError && typeof e.detail === 'string'
          ? e.detail : "Couldn't upload the file. Try again.")
      }
    }
    if (alive.current) setBusy(false)
  }

  async function copyParagraph() {
    try {
      await navigator.clipboard.writeText(AI_PARAGRAPH)
      if (alive.current) setCopy('copied')
    } catch {
      if (alive.current) setCopy('failed')
    }
  }

  return (
    <div className="interactive-settings">
      <div className="row">
        <label className="btn">
          {s.file ? 'Replace the HTML file' : 'Upload the HTML file'}
          <input
            key={inputKey}
            className="visually-hidden"
            type="file"
            accept=".html,.htm"
            aria-label={`Step ${stepNumber} HTML file`}
            disabled={busy}
            onChange={(e) => {
              const file = e.target.files?.[0]
              setInputKey((k) => k + 1)
              if (file) void upload(file)
            }}
          />
        </label>
        {s.file ? (
          <span className="interactive-file">
            <span>{s.name || 'Uploaded page'}</span>
            {uploaded?.file === s.file && <span className="muted">{sizeText(uploaded.size)}</span>}
          </span>
        ) : (
          <span className="muted">No file yet</span>
        )}
        <button type="button" className="btn" disabled={!s.file} aria-expanded={trying && !!s.file}
          aria-controls={trying && s.file ? tryId : undefined} onClick={() => setTrying((v) => !v)}>
          Try it{step}
        </button>
        <button type="button" className="btn" aria-expanded={howTo}
          aria-controls={howTo ? howToId : undefined} onClick={() => setHowTo((v) => !v)}>
          How to write one{step}
        </button>
      </div>
      {busy && <p role="status">Uploading…</p>}
      {error && <p role="alert" className="error">{error}</p>}
      {howTo && (
        <div id={howToId} className="interactive-howto">
          <p>Give this to the AI that writes the interactive, with what it should teach:</p>
          <p className="interactive-prompt">{AI_PARAGRAPH}</p>
          <div className="row">
            <button type="button" className="btn btn-small" onClick={() => void copyParagraph()}>Copy{step}</button>
            <button type="button" className="btn btn-small" onClick={downloadStarter}>
              Download the starter file{step}
            </button>
            {copy && (
              <span role="status" className="muted">
                {copy === 'copied' ? 'Copied' : "Couldn't copy. Select the text and copy it."}
              </span>
            )}
          </div>
        </div>
      )}
      {trying && s.file && (
        <div id={tryId} className="interactive-try">
          <p className="muted">Nothing the page reports is kept while you try it.</p>
          {/* Keyed by file: a new page starts with nothing saved in the preview's memory. */}
          <InteractiveFrame key={s.file} file={s.file} title={`Try it: ${s.name || 'the interactive'}`}
            mode="preview" stepId={0} />
        </div>
      )}
    </div>
  )
}
