import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import { handoutView, lessonDetail } from '../../test/fixtures'
import { ORIGIN, server } from '../../test/msw'
import { renderRoute } from '../../test/router'
import type { TeacherHandout } from '../handout/types'
import HandoutReview from './HandoutReview'

const L = `${ORIGIN}/api/teacher/lessons/7`

function mount(view: TeacherHandout = handoutView) {
  server.use(
    http.get(L, () => HttpResponse.json(lessonDetail)),
    http.get(`${L}/handout`, () => HttpResponse.json(view)),
  )
  return renderRoute(<HandoutReview />, {
    path: '/teacher/lessons/:lid/handout',
    url: '/teacher/lessons/7/handout',
    routes: [{ path: '/teacher/lessons/:lid', element: <p>editor page</p> }],
  })
}

/** What a write would return once a blank 30 was changed. */
const withBlank30 = (patch: Partial<TeacherHandout['blanks'][number]>): TeacherHandout => ({
  ...handoutView,
  blanks: handoutView.blanks.map((b) => (b.id === 30 ? { ...b, ...patch } : b)),
})

describe('HandoutReview report and layout', () => {
  it('shows the report lines and the sections', async () => {
    mount({ ...handoutView, report: ['Table 2 was kept as a table.', 'An equation became text.'] })
    expect(await screen.findByText('Table 2 was kept as a table.')).toBeTruthy()
    expect(screen.getByText('An equation became text.')).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Loops' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Functions' })).toBeTruthy()
    expect(screen.getByText('Use a', { exact: false })).toBeTruthy()
  })

  it('says when the lesson has no handout', async () => {
    server.use(
      http.get(L, () => HttpResponse.json(lessonDetail)),
      http.get(`${L}/handout`, () => HttpResponse.json({ detail: 'This lesson has no handout' }, { status: 404 })),
    )
    renderRoute(<HandoutReview />, {
      path: '/teacher/lessons/:lid/handout', url: '/teacher/lessons/7/handout',
    })
    expect((await screen.findByRole('alert')).textContent).toBe('This lesson has no handout')
  })
})

describe('HandoutReview slide ticks', () => {
  it('shows the deck thumbnails as toggle buttons, pressed for the tied slides', async () => {
    mount()
    const s1 = await screen.findByRole('button', { name: 'Slide 1 for Loops' })
    expect(s1.getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', { name: 'Slide 2 for Loops' }).getAttribute('aria-pressed')).toBe('false')
    expect(screen.getByRole('button', { name: 'Slide 3 for Loops' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Slide 1 for Functions' }).getAttribute('aria-pressed')).toBe('false')
    expect(s1.querySelector('img')!.getAttribute('src')).toBe(`${ORIGIN}/api/files/thumb1`)
  })

  it('sends the new list when a slide is toggled on, then shows the server answer', async () => {
    let body: unknown = null
    server.use(http.put(`${L}/handout/sections/5/slides`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json({
        ...handoutView, sections: handoutView.sections.map((s) => (s.id === 5 ? { ...s, slides: [1, 2] } : s)),
      })
    }))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Slide 2 for Loops' }))
    await waitFor(() => expect(body).toEqual({ slides: [1, 2] }))
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Slide 2 for Loops' }).getAttribute('aria-pressed')).toBe('true'))
  })

  it('sends the list without a slide that is toggled off', async () => {
    let body: unknown = null
    server.use(http.put(`${L}/handout/sections/5/slides`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json(handoutView)
    }))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Slide 1 for Loops' }))
    await waitFor(() => expect(body).toEqual({ slides: [] }))
  })

  it('shows the reason for a 409 and leaves the toggle as it was', async () => {
    server.use(http.put(`${L}/handout/sections/5/slides`, () =>
      HttpResponse.json({ detail: 'End the live lesson before changing the handout' }, { status: 409 })))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Slide 2 for Loops' }))
    expect((await screen.findByRole('alert')).textContent).toBe('End the live lesson before changing the handout')
    expect(screen.getByRole('button', { name: 'Slide 2 for Loops' }).getAttribute('aria-pressed')).toBe('false')
  })
})

describe('HandoutReview blanks', () => {
  it('names a blank by its number and answer, or says it has none', async () => {
    mount()
    expect(await screen.findByRole('button', { name: 'Blank 3: for loop' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Blank 4: no answer yet' })).toBeTruthy()
  })

  it('opens the editor with the answers one per line and Match case, and saves the lines', async () => {
    let body: unknown = null
    server.use(http.patch(`${L}/handout/blanks/30`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json(withBlank30({ answers: ['for loop', 'while loop'] }))
    }))
    mount()
    const user = userEvent.setup()
    expect(screen.queryByLabelText('Answers, one per line')).toBeNull()
    await user.click(await screen.findByRole('button', { name: 'Blank 3: for loop' }))
    const box = screen.getByLabelText('Answers, one per line') as HTMLTextAreaElement
    expect(box.value).toBe('for loop')
    expect((screen.getByLabelText('Match case') as HTMLInputElement).checked).toBe(false)
    await user.click(box)
    await user.keyboard('{Control>}{End}{/Control}{Enter}while loop')
    await user.click(screen.getByLabelText('Match case'))
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(body).toEqual({ answers: ['for loop', 'while loop'], match_case: true }))
    expect(await screen.findByRole('button', { name: 'Blank 3: for loop / while loop' })).toBeTruthy()
    expect(screen.queryByLabelText('Answers, one per line')).toBeNull()
  })

  it('drops empty lines when saving', async () => {
    let body: unknown = null
    server.use(http.patch(`${L}/handout/blanks/31`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json(handoutView)
    }))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Blank 4: no answer yet' }))
    await user.type(screen.getByLabelText('Answers, one per line'), '  a  {Enter}{Enter}b')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(body).toEqual({ answers: ['a', 'b'], match_case: true }))
  })

  it('shows the reason when a save is refused and keeps the editor open', async () => {
    server.use(http.patch(`${L}/handout/blanks/30`, () =>
      HttpResponse.json({ detail: 'An answer is over 200 characters' }, { status: 422 })))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Blank 3: for loop' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect((await screen.findByRole('alert')).textContent).toBe('An answer is over 200 characters')
    expect(screen.getByLabelText('Answers, one per line')).toBeTruthy()
  })

  it('turns a blank back into text', async () => {
    let called = false
    const after: TeacherHandout = {
      ...handoutView,
      sections: handoutView.sections.map((s) => s.id !== 5 ? s : {
        ...s, blocks: [{ t: 'p', runs: [{ id: 1, text: 'Use a for loop to repeat.' }] }, s.blocks[1]],
      }),
      blanks: handoutView.blanks.filter((b) => b.id !== 30),
    }
    server.use(http.delete(`${L}/handout/blanks/30`, () => { called = true; return HttpResponse.json(after) }))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Blank 3: for loop' }))
    await user.click(screen.getByRole('button', { name: 'Turn back into text' }))
    await waitFor(() => expect(called).toBe(true))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Blank 3: for loop' })).toBeNull())
    expect(screen.getByText('Use a for loop to repeat.')).toBeTruthy()
  })

  it('shows the reason when a blank cannot be turned back', async () => {
    server.use(http.delete(`${L}/handout/blanks/30`, () => HttpResponse.json(
      { detail: 'Students have answered this blank in an earlier lesson, so it stays a blank' }, { status: 409 })))
    mount()
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Blank 3: for loop' }))
    await user.click(screen.getByRole('button', { name: 'Turn back into text' }))
    expect((await screen.findByRole('alert')).textContent)
      .toBe('Students have answered this blank in an earlier lesson, so it stays a blank')
    expect(screen.getByRole('button', { name: 'Blank 3: for loop' })).toBeTruthy()
  })
})

describe('HandoutReview make a blank', () => {
  const runText = (container: HTMLElement, id: number) =>
    container.querySelector(`[data-run="${id}"]`)!.firstChild as Text
  const select = (a: Text, from: number, b: Text, to: number) => act(() => {
    window.getSelection()!.setBaseAndExtent(a, from, b, to)
    document.dispatchEvent(new Event('selectionchange'))
  })

  it('sends code-point offsets for a word selected inside one run', async () => {
    let body: unknown = null
    server.use(http.post(`${L}/handout/blanks`, async ({ request }) => {
      body = await request.json()
      return HttpResponse.json(handoutView)
    }))
    const { container } = mount()
    await screen.findByRole('button', { name: 'Blank 3: for loop' })
    expect(screen.queryByRole('button', { name: 'Make a blank' })).toBeNull()
    const node = runText(container, 3)
    expect(node.data).toBe('😀 for loop')
    // UTF-16 units 7..11 are "loop"; the emoji is one code point, so the server wants 6..10.
    select(node, 7, node, 11)
    const user = userEvent.setup()
    await user.click(await screen.findByRole('button', { name: 'Make a blank' }))
    await waitFor(() => expect(body).toEqual({ section_id: 5, run_id: 3, start: 6, end: 10 }))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Make a blank' })).toBeNull())
  })

  it('offers nothing for a selection across two runs', async () => {
    const { container } = mount()
    await screen.findByRole('button', { name: 'Blank 3: for loop' })
    select(runText(container, 3), 7, runText(container, 4), 4)
    expect(screen.queryByRole('button', { name: 'Make a blank' })).toBeNull()
  })

  it('offers nothing for a collapsed selection, and drops the offer when the selection goes', async () => {
    const { container } = mount()
    await screen.findByRole('button', { name: 'Blank 3: for loop' })
    const node = runText(container, 3)
    select(node, 3, node, 3)
    expect(screen.queryByRole('button', { name: 'Make a blank' })).toBeNull()
    select(node, 7, node, 11)
    expect(screen.getByRole('button', { name: 'Make a blank' })).toBeTruthy()
    select(node, 7, node, 7)
    expect(screen.queryByRole('button', { name: 'Make a blank' })).toBeNull()
  })

  it('shows the reason when the server refuses the blank', async () => {
    server.use(http.post(`${L}/handout/blanks`, () =>
      HttpResponse.json({ detail: 'Select a word first' }, { status: 422 })))
    const { container } = mount()
    await screen.findByRole('button', { name: 'Blank 3: for loop' })
    const node = runText(container, 3)
    select(node, 2, node, 3)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Make a blank' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Select a word first')
  })
})

describe('HandoutReview re-upload', () => {
  it('uploads a new version and shows what it returns', async () => {
    let seen: FormDataEntryValue | null = null
    server.use(http.put(`${L}/handout`, async ({ request }) => {
      seen = (await request.formData()).get('file')
      return HttpResponse.json({ ...handoutView, report: ['A new line about version two.'] })
    }))
    mount()
    const user = userEvent.setup()
    await user.upload(await screen.findByLabelText('Upload a new version'), new File(['x'], 'v2.docx'))
    await waitFor(() => expect((seen as File | null)?.name).toBe('v2.docx'))
    expect(await screen.findByText('A new line about version two.')).toBeTruthy()
    expect(screen.queryByText('Table 2 was kept as a table.')).toBeNull()
  })

  it('shows the server reason when a re-upload is refused', async () => {
    server.use(http.put(`${L}/handout`, () =>
      HttpResponse.json({ detail: 'Students have answered blank 3.' }, { status: 409 })))
    mount()
    const user = userEvent.setup()
    await user.upload(await screen.findByLabelText('Upload a new version'), new File(['x'], 'v2.docx'))
    const alert = await screen.findByRole('alert')
    expect(within(alert).getByText('Students have answered blank 3.')).toBeTruthy()
  })
})
