import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { BASE } from '../../lib/api'
import { setTeacherToken } from '../../lib/auth'
import { ORIGIN, recordAll, server } from '../../test/msw'
import { AI_PARAGRAPH, STARTER_HTML } from './authoring'
import SettingsEditor from './SettingsEditor'

const SHA = 'b2'.repeat(32)
const UPLOAD = `${ORIGIN}/api/teacher/lessons/7/interactives`

/** The editor with its settings held as the lesson editor holds them. */
function Host({ initial, onChange }: { initial: unknown; onChange(next: unknown): void }) {
  const [settings, setSettings] = useState(initial)
  return (
    <SettingsEditor stepNumber={2} lessonId={7} deck={null} settings={settings}
      onChange={(next) => { setSettings(next); onChange(next) }} />
  )
}
const mount = (initial: unknown = { file: '', name: '' }) => {
  setTeacherToken('t')
  const onChange = vi.fn()
  render(<Host initial={initial} onChange={onChange} />)
  return onChange
}
const html = (name = 'angles.html', size = 3000) =>
  new File(['<p>' + 'x'.repeat(size - 3)], name, { type: 'text/html' })

afterEach(() => {
  vi.restoreAllMocks()
})

describe('interactive SettingsEditor', () => {
  it('uploads the file as multipart field "file", sets {file, name} and shows the name and size', async () => {
    let got: FormDataEntryValue | null = null
    server.use(http.post(UPLOAD, async ({ request }) => {
      got = (await request.formData()).get('file')
      return HttpResponse.json({ file: SHA, name: 'angles.html', size: 3000 })
    }))
    const onChange = mount()
    expect(screen.getByText('No file yet')).toBeInTheDocument()
    const input = screen.getByLabelText('Step 2 HTML file')
    expect(input).toHaveAttribute('accept', '.html,.htm')
    await userEvent.setup().upload(input, html())
    await waitFor(() => expect(onChange).toHaveBeenCalledWith({ file: SHA, name: 'angles.html' }))
    expect((got as File | null)?.name).toBe('angles.html')
    expect(screen.getByText('angles.html')).toBeInTheDocument()
    expect(screen.getByText('3 KB')).toBeInTheDocument()
  })

  it("shows the server's reason when the upload is refused", async () => {
    server.use(http.post(UPLOAD, () =>
      HttpResponse.json({ detail: 'That file is over 5 MB.' }, { status: 413 })))
    const onChange = mount()
    await userEvent.setup().upload(screen.getByLabelText('Step 2 HTML file'), html())
    expect((await screen.findByRole('alert')).textContent).toBe('That file is over 5 MB.')
    expect(onChange).not.toHaveBeenCalled()
  })

  it('shows the name of a file uploaded before', () => {
    mount({ file: SHA, name: 'quiz.html' })
    expect(screen.getByText('quiz.html')).toBeInTheDocument()
    expect(screen.queryByText('No file yet')).toBeNull()
  })

  it('"Try it" shows the page in a preview frame, which sends nothing', async () => {
    const seen = recordAll()
    mount({ file: SHA, name: 'quiz.html' })
    const user = userEvent.setup()
    const tryIt = screen.getByRole('button', { name: 'Try it, step 2' })
    expect(tryIt).toHaveAttribute('aria-expanded', 'false')
    expect(document.querySelector('iframe')).toBeNull()
    await user.click(tryIt)
    expect(tryIt).toHaveAttribute('aria-expanded', 'true')
    const frame = screen.getByTitle('Try it: quiz.html') as HTMLIFrameElement
    expect(frame.getAttribute('src')).toBe(`${BASE}/api/interactives/${SHA}`)
    expect(frame.getAttribute('sandbox')).toBe('allow-scripts allow-forms allow-modals')
    const win = frame.contentWindow!
    const post = vi.spyOn(win, 'postMessage').mockImplementation(() => {})
    const page = (data: unknown) =>
      act(() => { window.dispatchEvent(new MessageEvent('message', { data, source: win })) })
    page({ tlp: 1, id: 't-1', call: 'save', state: { a: 1 } })
    await waitFor(() => expect(post).toHaveBeenCalledWith({ tlp: 1, id: 't-1', ok: true, value: null }, '*'))
    page({ tlp: 1, call: 'progress', value: 0.5 })
    page({ tlp: 1, id: 't-2', call: 'load' })
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2))
    expect(post).toHaveBeenLastCalledWith({ tlp: 1, id: 't-2', ok: true, value: { a: 1 } }, '*')
    expect(seen).toEqual([])
    await user.click(tryIt)
    expect(document.querySelector('iframe')).toBeNull()
  })

  it('"Try it" is off until a file is uploaded', () => {
    mount()
    expect(screen.getByRole('button', { name: 'Try it, step 2' })).toBeDisabled()
  })

  it('"How to write one" shows the paragraph for the AI, with a Copy button', async () => {
    mount()
    const user = userEvent.setup()
    // user-event puts a clipboard on navigator; its readText cannot read Node's Blob (setup.ts)
    const write = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined)
    expect(screen.queryByText(AI_PARAGRAPH)).toBeNull()
    await user.click(screen.getByRole('button', { name: 'How to write one, step 2' }))
    expect(screen.getByText(AI_PARAGRAPH)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Copy, step 2' }))
    expect(write).toHaveBeenCalledWith(AI_PARAGRAPH)
    expect(await screen.findByRole('status')).toHaveTextContent('Copied')
  })

  it('"Download the starter file" saves STARTER_HTML as interactive-starter.html', async () => {
    const create = vi.fn<(blob: Blob) => string>(() => 'blob:starter')
    const revoke = vi.fn()
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    mount()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'How to write one, step 2' }))
    await user.click(screen.getByRole('button', { name: 'Download the starter file, step 2' }))
    expect(click).toHaveBeenCalledTimes(1)
    const link = click.mock.contexts[0] as HTMLAnchorElement
    expect(link.download).toBe('interactive-starter.html')
    expect(link.getAttribute('href')).toBe('blob:starter')
    const blob = create.mock.calls[0][0]
    expect(blob.type).toBe('text/html')
    expect(await blob.text()).toBe(STARTER_HTML)
    expect(revoke).toHaveBeenCalledWith('blob:starter')
  })
})

describe('authoring', () => {
  it("AI_PARAGRAPH is the agreed paragraph, word for word, with the sandbox's limits", () => {
    expect(AI_PARAGRAPH).toBe(
      'Write this interactive as one self-contained HTML file. You may load libraries only from ' +
      'cdnjs.cloudflare.com, cdn.jsdelivr.net or unpkg.com, and fonts from Google Fonts; it cannot ' +
      'fetch anything or send data anywhere. Put pictures in the file as data: URLs or load them ' +
      'from those three sites, and put sounds in the file as data: URLs. Do not use localStorage, ' +
      'sessionStorage, cookies or IndexedDB: in the lesson they throw an error. The lesson platform ' +
      'gives the page a `lesson` object. Report what the student does with it: `lesson.progress(f)` ' +
      'with a fraction from 0 to 1; `lesson.score(points, max)`; `lesson.event(name, data)` for a ' +
      'notable action (a name up to 64 characters, data a small JSON object under 2 KB, at most 10 a ' +
      'second); `lesson.complete()` when the student finishes. `await lesson.save(state)` keeps a ' +
      'JSON object up to 64 KB for this student, and `await lesson.load()` gives it back (`null` the ' +
      'first time), so the student can come back to their work: use these instead of browser ' +
      'storage, and save when something meaningful changes (an answer checked, a part finished), ' +
      'not on every keystroke. Never ask for the student\'s name. The page must still work if ' +
      '`lesson` calls do nothing (opened on its own). Do not declare your own variable called `lesson`.',
    )
  })

  it('STARTER_HTML is under 80 lines, uses every call, and declares no variable called lesson', () => {
    expect(STARTER_HTML.split('\n').length).toBeLessThan(80)
    for (const call of ['progress', 'score', 'event', 'complete', 'save', 'load']) {
      expect(STARTER_HTML, call).toMatch(new RegExp(`\\blesson\\.${call}\\(`))
    }
    expect(STARTER_HTML).not.toMatch(/\b(?:var|let|const|function)\s+lesson\b/)
    expect(STARTER_HTML).toMatch(/type="range"/)
    expect(STARTER_HTML.match(/<fieldset>/g)).toHaveLength(3)
    expect(STARTER_HTML).toMatch(/>Finish</)
    expect(STARTER_HTML).not.toMatch(/fetch\(|XMLHttpRequest|WebSocket/)
    // what the paragraph asks of a page: no browser storage, and saves on a change, not each key
    expect(STARTER_HTML).not.toMatch(/localStorage|sessionStorage|document\.cookie|indexedDB/i)
    expect(STARTER_HTML).not.toMatch(/addEventListener\('(?:input|keyup|keydown)'/)
  })
})
