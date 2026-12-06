import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { LessonDetail } from '../../lib/types'
import { lessonDetail } from '../../test/fixtures'
import { ORIGIN, server } from '../../test/msw'
import { renderRoute } from '../../test/router'
import LessonEditor from './LessonEditor'

const NOTE = "Click animations show as the finished slide, and videos don't play."
const URL7 = `${ORIGIN}/api/teacher/lessons/7`

const mount = () => renderRoute(<LessonEditor />, {
  path: '/teacher/lessons/:lid',
  url: '/teacher/lessons/7',
  routes: [{ path: '/teacher/lessons', element: <p>lesson list</p> }],
})
const serve = (d: LessonDetail) => server.use(http.get(URL7, () => HttpResponse.json(d)))
const withDeck = (deck: LessonDetail['deck'], steps: LessonDetail['steps'] = []): LessonDetail =>
  ({ ...lessonDetail, deck, steps })
const pptx = () => new File(['x'], 'deck.pptx')

afterEach(() => { vi.useRealTimers() })

// Under fake timers testing-library's findBy* would wait on the faked setTimeout and hang, so
// these tests wait on the real one, captured before any fake is installed.
const realSetTimeout = globalThis.setTimeout
const until = async (check: () => void) => {
  for (let i = 0; ; i += 1) {
    try { check(); return } catch (e) { if (i > 100) throw e }
    await act(async () => { await new Promise((r) => realSetTimeout(r, 10)) })
  }
}
const seen = (text: string) => until(() => { expect(screen.getByText(text)).toBeTruthy() })
const seenAlt = (alt: string) => until(() => { expect(screen.getByAltText(alt)).toBeTruthy() })

describe('LessonEditor deck panel', () => {
  it('always shows the animation and video line, with or without a deck', async () => {
    serve(withDeck(null))
    mount()
    expect(await screen.findByText(NOTE)).toBeTruthy()
  })

  it('shows Converting until the polled deck is ready, then thumbnails and notes', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    let gets = 0
    server.use(
      http.get(URL7, () => {
        gets += 1
        return HttpResponse.json(gets < 3 ? withDeck({ status: 'converting', error: null, slide_count: 0, slides: [] })
          : lessonDetail)
      }),
    )
    mount()
    await until(() => { expect(screen.getByLabelText('Upload PowerPoint')).toBeTruthy() })
    // first load: converting already (gets === 1)
    await seen('Converting…')
    expect(screen.queryByAltText('Slide 1')).toBeNull()
    await act(() => vi.advanceTimersByTimeAsync(2000))
    expect(screen.getByText('Converting…')).toBeTruthy() // second answer still converting
    await act(() => vi.advanceTimersByTimeAsync(2000))
    await seenAlt('Slide 1')
    expect(screen.queryByText('Converting…')).toBeNull()
    expect(screen.getByText('Say hello')).toBeTruthy()
    expect(screen.getByText('Define the word')).toBeTruthy()
    expect(screen.getByAltText('Slide 1').getAttribute('src')).toBe(`${ORIGIN}/api/files/thumb1`)
  })

  it('stops polling once the deck is no longer converting, and on unmount', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    let gets = 0
    server.use(http.get(URL7, () => {
      gets += 1
      return HttpResponse.json(gets === 1
        ? withDeck({ status: 'converting', error: null, slide_count: 0, slides: [] }) : lessonDetail)
    }))
    const { unmount } = mount()
    await seen('Converting…')
    await act(() => vi.advanceTimersByTimeAsync(2000))
    await seenAlt('Slide 1')
    const after = gets
    await act(() => vi.advanceTimersByTimeAsync(10000))
    expect(gets).toBe(after)

    // and a converting page that unmounts leaves no timer behind
    gets = 0
    server.use(http.get(URL7, () => {
      gets += 1
      return HttpResponse.json(withDeck({ status: 'converting', error: null, slide_count: 0, slides: [] }))
    }))
    unmount()
    const second = mount()
    await seen('Converting…')
    const before = gets
    second.unmount()
    await act(() => vi.advanceTimersByTimeAsync(10000))
    expect(gets).toBe(before)
  })

  it('never has two polls in flight, and stops once the deck is ready', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const converting = withDeck({ status: 'converting', error: null, slide_count: 0, slides: [] })
    let calls = 0
    let inFlight = 0
    let maxInFlight = 0
    let release: (d: LessonDetail) => void = () => {}
    server.use(http.get(URL7, async () => {
      calls += 1
      if (calls === 1) return HttpResponse.json(converting)
      inFlight += 1
      maxInFlight = Math.max(maxInFlight, inFlight)
      const d = await new Promise<LessonDetail>((r) => { release = r })
      inFlight -= 1
      return HttpResponse.json(d)
    }))
    mount()
    await seen('Converting…')
    await act(() => vi.advanceTimersByTimeAsync(2000))
    expect(calls).toBe(2)
    // the second poll is slower than the interval: nothing else may start meanwhile
    await act(() => vi.advanceTimersByTimeAsync(7000))
    expect(calls).toBe(2)
    await act(async () => { release(converting); await vi.advanceTimersByTimeAsync(0) })
    await act(() => vi.advanceTimersByTimeAsync(2000))
    expect(calls).toBe(3)
    await act(async () => { release(lessonDetail); await vi.advanceTimersByTimeAsync(0) })
    await seenAlt('Slide 1')
    await act(() => vi.advanceTimersByTimeAsync(10000))
    expect(calls).toBe(3)
    expect(maxInFlight).toBe(1)
  })

  it('shows a failed deck error beside the upload button', async () => {
    serve(withDeck({ status: 'failed', error: 'That file would not convert.', slide_count: 0, slides: [] }))
    mount()
    expect(await screen.findByText('That file would not convert.')).toBeTruthy()
    expect(screen.getByLabelText('Upload PowerPoint')).toBeTruthy()
    expect(screen.getByText(NOTE)).toBeTruthy()
  })

  it('keeps the old thumbnails while a re-upload converts', async () => {
    serve({ ...lessonDetail, deck: { ...lessonDetail.deck!, status: 'converting' } })
    mount()
    expect(await screen.findByText('Converting the new deck…')).toBeTruthy()
    expect(screen.getByAltText('Slide 2')).toBeTruthy()
  })

  it('uploads the file as multipart field "file"', async () => {
    let seen: FormDataEntryValue | null = null
    server.use(
      http.get(URL7, () => HttpResponse.json(withDeck(null))),
      http.put(`${URL7}/deck`, async ({ request }) => {
        seen = (await request.formData()).get('file')
        return HttpResponse.json({ job_id: 1 }, { status: 202 })
      }),
    )
    mount()
    const user = userEvent.setup()
    await user.upload(await screen.findByLabelText('Upload PowerPoint'), pptx())
    await waitFor(() => expect((seen as File | null)?.name).toBe('deck.pptx'))
  })

  it.each([
    [409, 'The slides are still converting. Try again in a moment.'],
    [413, 'That file is over 50 MB.'],
    [415, 'Upload a PowerPoint file (.pptx).'],
  ])('shows the server message for a %i upload', async (status, message) => {
    server.use(
      http.get(URL7, () => HttpResponse.json(withDeck(null))),
      http.put(`${URL7}/deck`, () => HttpResponse.json({ detail: message }, { status })),
    )
    mount()
    const user = userEvent.setup()
    await user.upload(await screen.findByLabelText('Upload PowerPoint'), pptx())
    expect((await screen.findByRole('alert')).textContent).toBe(message)
  })

  it('says uploaded, not failed, when the refresh after an upload fails', async () => {
    let gets = 0
    server.use(
      http.get(URL7, () => {
        gets += 1
        return gets === 1 ? HttpResponse.json(withDeck(null)) : HttpResponse.json({ detail: 'boom' }, { status: 500 })
      }),
      http.put(`${URL7}/deck`, () => HttpResponse.json({ job_id: 1 }, { status: 202 })),
    )
    mount()
    const user = userEvent.setup()
    await user.upload(await screen.findByLabelText('Upload PowerPoint'), pptx())
    expect((await screen.findByRole('alert')).textContent)
      .toBe("Uploaded, but the page couldn't refresh. Reload the page.")
  })

  it('collapses each slide note', async () => {
    serve(lessonDetail)
    mount()
    const details = (await screen.findByText('Say hello')).closest('details')
    expect(details).not.toBeNull()
    expect(details!.open).toBe(false)
  })
})

describe('LessonEditor steps', () => {
  it('gives every control of every step its own accessible name', async () => {
    const three: LessonDetail = {
      ...lessonDetail,
      steps: [1, 2, 3].map((n) => ({
        id: 20 + n, position: n, type: 'slides', title: `S${n}`, settings: { first: n, last: n },
      })),
    }
    serve(three)
    mount()
    expect(await screen.findByRole('button', { name: 'Remove step 2' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Move step 2 up' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Move step 2 down' })).toBeTruthy()
    expect((screen.getByLabelText('Step 3 title') as HTMLInputElement).value).toBe('S3')
    expect((screen.getByLabelText('Step 3 first slide') as HTMLInputElement).value).toBe('3')
    expect(screen.getByLabelText('Step 2 last slide')).toBeTruthy()
  })

  it('adds a slides step and saves the whole list', async () => {
    let body: unknown = null
    server.use(
      http.get(URL7, () => HttpResponse.json(withDeck(lessonDetail.deck))),
      http.put(`${URL7}/steps`, async ({ request }) => {
        body = await request.json()
        return HttpResponse.json({ steps: [], problems: [] })
      }),
    )
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Add slides step' }))
    // default: first 1, last = the slide count
    expect((screen.getByLabelText('Step 1 first slide') as HTMLInputElement).value).toBe('1')
    expect((screen.getByLabelText('Step 1 last slide') as HTMLInputElement).value).toBe('3')
    await user.type(screen.getByLabelText('Step 1 title'), 'Warm-up')
    await user.click(screen.getByRole('button', { name: 'Save steps' }))
    await waitFor(() => expect(body).toEqual({
      steps: [{ type: 'slides', title: 'Warm-up', settings: { first: 1, last: 3 } }],
    }))
  })

  it('adds an interactive step, uploads its page to this lesson and saves {file, name}', async () => {
    const sha = 'c3'.repeat(32)
    let body: unknown = null
    server.use(
      http.get(URL7, () => HttpResponse.json(withDeck(lessonDetail.deck))),
      http.post(`${URL7}/interactives`, () => HttpResponse.json({ file: sha, name: 'angles.html', size: 900 })),
      http.put(`${URL7}/steps`, async ({ request }) => {
        body = await request.json()
        return HttpResponse.json({ steps: [], problems: [] })
      }),
    )
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Add interactive step' }))
    const input = await screen.findByLabelText('Step 1 HTML file')
    await user.upload(input, new File(['<p>hi</p>'], 'angles.html', { type: 'text/html' }))
    await screen.findByText('angles.html')
    await user.click(screen.getByRole('button', { name: 'Save steps' }))
    await waitFor(() => expect(body).toEqual({
      steps: [{ type: 'interactive', title: '', settings: { file: sha, name: 'angles.html' } }],
    }))
  })

  it('edits first and last, and shows the slide at each end', async () => {
    serve(lessonDetail)
    mount()
    const user = userEvent.setup()
    await screen.findByLabelText('Step 1 title')
    expect(screen.getByAltText('First slide: slide 1').getAttribute('src')).toBe(`${ORIGIN}/api/files/thumb1`)
    expect(screen.getByAltText('Last slide: slide 2').getAttribute('src')).toBe(`${ORIGIN}/api/files/thumb2`)
    const last = screen.getByLabelText('Step 1 last slide')
    await user.clear(last)
    await user.type(last, '3')
    expect(screen.getByAltText('Last slide: slide 3').getAttribute('src')).toBe(`${ORIGIN}/api/files/thumb3`)
  })

  it('moves and removes steps, sending ids of the steps that exist', async () => {
    let body: { steps: { id?: number; title: string }[] } | null = null
    const two: LessonDetail = {
      ...lessonDetail,
      steps: [
        { id: 11, position: 1, type: 'slides', title: 'One', settings: { first: 1, last: 1 } },
        { id: 12, position: 2, type: 'slides', title: 'Two', settings: { first: 2, last: 2 } },
        { id: 13, position: 3, type: 'slides', title: 'Three', settings: { first: 3, last: 3 } },
      ],
    }
    server.use(
      http.get(URL7, () => HttpResponse.json(two)),
      http.put(`${URL7}/steps`, async ({ request }) => {
        body = (await request.json()) as typeof body
        return HttpResponse.json({ steps: two.steps, problems: [] })
      }),
    )
    mount()
    const user = userEvent.setup()
    await screen.findByDisplayValue('One')
    const items = () => screen.getAllByRole('listitem').filter((li) => li.dataset.step !== undefined)
    // Up on the first and Down on the last are disabled
    expect((within(items()[0]).getByRole('button', { name: /^Move step \d up$/ }) as HTMLButtonElement).disabled).toBe(true)
    expect((within(items()[2]).getByRole('button', { name: /^Move step \d down$/ }) as HTMLButtonElement).disabled).toBe(true)
    await user.click(within(items()[1]).getByRole('button', { name: /^Move step \d up$/ }))
    await user.click(within(items()[2]).getByRole('button', { name: /^Remove step \d$/ }))
    await user.click(screen.getByRole('button', { name: 'Save steps' }))
    await waitFor(() => expect(body).not.toBeNull())
    expect(body!.steps.map((s) => [s.id, s.title])).toEqual([[12, 'Two'], [11, 'One']])
  })

  it('shows a 422 beside the step it names', async () => {
    const two: LessonDetail = {
      ...lessonDetail,
      steps: [
        { id: 11, position: 1, type: 'slides', title: 'One', settings: { first: 1, last: 1 } },
        { id: 12, position: 2, type: 'slides', title: 'Two', settings: { first: 2, last: 9 } },
      ],
    }
    server.use(
      http.get(URL7, () => HttpResponse.json(two)),
      http.put(`${URL7}/steps`, () => HttpResponse.json(
        { detail: { step: 1, message: 'The last slide is past the end of the deck.' } }, { status: 422 })),
    )
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Save steps' }))
    const alert = await screen.findByText('The last slide is past the end of the deck.')
    const items = screen.getAllByRole('listitem').filter((li) => li.dataset.step !== undefined)
    expect(items[1].contains(alert)).toBe(true)
    expect(items[0].contains(alert)).toBe(false)
  })

  it('renders problems as a warning band above the steps', async () => {
    serve({ ...lessonDetail, problems: ['Step 1 points past the end of the deck.'] })
    mount()
    const band = await screen.findByRole('status')
    expect(band.textContent).toContain('Step 1 points past the end of the deck.')
    const firstStep = screen.getByLabelText('Step 1 title')
    expect(band.compareDocumentPosition(firstStep) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('warns before leaving with unsaved changes, and not otherwise', async () => {
    serve(lessonDetail)
    mount()
    const user = userEvent.setup()
    await screen.findByLabelText('Step 1 title')
    const leave = () => {
      const e = new Event('beforeunload', { cancelable: true })
      window.dispatchEvent(e)
      return e.defaultPrevented
    }
    expect(leave()).toBe(false)
    await user.type(screen.getByLabelText('Step 1 title'), '!')
    expect(leave()).toBe(true)
  })

  describe('leaving with unsaved steps', () => {
    const DIALOG = 'You have unsaved changes to the steps. Leave without saving?'

    it('opens a dialog; Stay keeps the page and the edit, Leave goes to the lesson list', async () => {
      serve(lessonDetail)
      mount()
      const user = userEvent.setup()
      await user.type(await screen.findByLabelText('Step 1 title'), '!')
      await user.click(screen.getByRole('link', { name: 'Lessons' }))
      const dialog = await screen.findByRole('dialog')
      expect(within(dialog).getByText(DIALOG)).toBeTruthy()
      await user.click(within(dialog).getByRole('button', { name: 'Stay' }))
      expect(screen.queryByRole('dialog')).toBeNull()
      expect((screen.getByLabelText('Step 1 title') as HTMLInputElement).value).toMatch(/!$/)
      expect(screen.queryByText('lesson list')).toBeNull()
      await user.click(screen.getByRole('link', { name: 'Lessons' }))
      await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Leave' }))
      expect(await screen.findByText('lesson list')).toBeTruthy()
    })

    it('goes straight to the lesson list with nothing unsaved', async () => {
      serve(lessonDetail)
      mount()
      const user = userEvent.setup()
      await screen.findByLabelText('Step 1 title')
      await user.click(screen.getByRole('link', { name: 'Lessons' }))
      expect(await screen.findByText('lesson list')).toBeTruthy()
      expect(screen.queryByRole('dialog')).toBeNull()
    })
  })

  it('clears the unsaved warning after a successful save', async () => {
    server.use(
      http.get(URL7, () => HttpResponse.json(lessonDetail)),
      http.put(`${URL7}/steps`, () => HttpResponse.json({
        steps: [{ ...lessonDetail.steps[0], title: 'Intro!' }], problems: [] })),
    )
    mount()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Step 1 title'), '!')
    await user.click(screen.getByRole('button', { name: 'Save steps' }))
    await screen.findByText('Saved.')
    const e = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(e)
    expect(e.defaultPrevented).toBe(false)
  })

  it('shows the server\'s reason when saving is refused with a 409', async () => {
    server.use(
      http.get(URL7, () => HttpResponse.json(lessonDetail)),
      http.put(`${URL7}/steps`, () => HttpResponse.json(
        { detail: 'End the live lesson before changing its steps' }, { status: 409 })),
    )
    mount()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Step 1 title'), '!')
    await user.click(screen.getByRole('button', { name: 'Save steps' }))
    expect(await screen.findByText('End the live lesson before changing its steps')).toBeTruthy()
    expect(screen.queryByText("Couldn't save the steps. Try again.")).toBeNull()
  })

  it('shows a plain-string 422 in the server\'s words, and anything else generically', async () => {
    let status = 422
    server.use(
      http.get(URL7, () => HttpResponse.json(lessonDetail)),
      http.put(`${URL7}/steps`, () => status === 422
        ? HttpResponse.json({ detail: 'A lesson has at most 50 steps' }, { status })
        : HttpResponse.json({ detail: 'boom' }, { status })),
    )
    mount()
    const user = userEvent.setup()
    await user.type(await screen.findByLabelText('Step 1 title'), '!')
    await user.click(screen.getByRole('button', { name: 'Save steps' }))
    expect(await screen.findByText('A lesson has at most 50 steps')).toBeTruthy()
    status = 500
    await user.click(screen.getByRole('button', { name: 'Save steps' }))
    expect(await screen.findByText("Couldn't save the steps. Try again.")).toBeTruthy()
  })

  it('does not start a lesson while there are unsaved step edits', async () => {
    serve(lessonDetail)
    mount()
    const user = userEvent.setup()
    const start = await screen.findByRole('button', { name: 'Start with a class' })
    expect(start).toBeEnabled()
    expect(screen.queryByText('Save your steps first')).toBeNull()
    await user.type(screen.getByLabelText('Step 1 title'), '!')
    expect(start).toBeDisabled()
    expect(screen.getByText('Save your steps first')).toBeTruthy()
    expect(start).toHaveAccessibleDescription('Save your steps first')
  })

  it('an open start panel cannot start the lesson once a step is edited, and can after Save', async () => {
    server.use(
      http.get(URL7, () => HttpResponse.json(lessonDetail)),
      http.get(`${ORIGIN}/api/teacher/classes`, () => HttpResponse.json(
        [{ id: 1, name: '3A', code: 'AAAAAA', student_count: 2, live_run_id: null }])),
      http.put(`${URL7}/steps`, () => HttpResponse.json({
        steps: [{ ...lessonDetail.steps[0], title: 'Intro!' }], problems: [] })),
    )
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Start with a class' }))
    await screen.findByLabelText('Class')
    expect(screen.getByRole('button', { name: 'Start lesson' })).toBeEnabled()
    await user.type(screen.getByLabelText('Step 1 title'), '!')
    expect(screen.getByRole('button', { name: 'Start lesson' })).toBeDisabled()
    expect(screen.getByText('Save your steps first')).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Save steps' }))
    await screen.findByText('Saved.')
    expect(screen.getByRole('button', { name: 'Start lesson' })).toBeEnabled()
    expect(screen.queryByText('Save your steps first')).toBeNull()
  })
})

describe('LessonEditor handout panel', () => {
  it('shows the handout summary under the slides, and the new counts after an upload', async () => {
    serve({ ...lessonDetail, handout: { version: 1, sections: 5, blanks: 12 } })
    server.use(http.put(`${URL7}/handout`, () => HttpResponse.json({
      version: 2, filename: 'a.docx', report: [],
      sections: [{ id: 1, position: 1, heading: 'A', slides: [], blocks: [] }],
      blanks: [],
    })))
    mount()
    expect(await screen.findByText('12 blanks in 5 sections')).toBeTruthy()
    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(headings.indexOf('Handout')).toBe(headings.indexOf('Slides') + 1)
    const user = userEvent.setup()
    await user.upload(screen.getByLabelText('Upload Word handout'), new File(['x'], 'a.docx'))
    expect(await screen.findByText('0 blanks in 1 section')).toBeTruthy()
  })
})
