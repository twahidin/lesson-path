import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { handoutView } from '../../test/fixtures'
import { ORIGIN, server } from '../../test/msw'
import { renderRoute } from '../../test/router'
import HandoutPanel from './HandoutPanel'

const URL_H = `${ORIGIN}/api/teacher/lessons/7/handout`
const docx = () => new File(['x'], 'loops.docx')

const mount = (handout: { version: number; sections: number; blanks: number } | null, onChange = vi.fn()) => {
  renderRoute(<HandoutPanel lessonId={7} handout={handout} onChange={onChange} />, {
    path: '/teacher/lessons/7',
    routes: [{ path: '/teacher/lessons/7/handout', element: <p>review page</p> }],
    url: '/teacher/lessons/7',
  })
  return onChange
}

describe('HandoutPanel', () => {
  it('uploads the .docx as multipart field "file" and reports the new counts', async () => {
    let seen: FormDataEntryValue | null = null
    server.use(http.put(URL_H, async ({ request }) => {
      seen = (await request.formData()).get('file')
      return HttpResponse.json(handoutView)
    }))
    const onChange = mount(null)
    const user = userEvent.setup()
    await user.upload(screen.getByLabelText('Upload Word handout'), docx())
    await waitFor(() => expect((seen as File | null)?.name).toBe('loops.docx'))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith({ version: 1, sections: 2, blanks: 2 }))
  })

  it('shows the 20 MB message for a 413', async () => {
    server.use(http.put(URL_H, () => HttpResponse.json({ detail: 'too big' }, { status: 413 })))
    const onChange = mount(null)
    const user = userEvent.setup()
    await user.upload(screen.getByLabelText('Upload Word handout'), docx())
    expect((await screen.findByRole('alert')).textContent).toBe('That file is over 20 MB.')
    expect(onChange).not.toHaveBeenCalled()
  })

  it('shows the server reason for an unreadable file', async () => {
    server.use(http.put(URL_H, () => HttpResponse.json({ detail: 'That is not a Word file.' }, { status: 422 })))
    mount(null)
    const user = userEvent.setup()
    await user.upload(screen.getByLabelText('Upload Word handout'), docx())
    expect((await screen.findByRole('alert')).textContent).toBe('That is not a Word file.')
  })

  it('summarises the handout and links to the review', async () => {
    mount({ version: 2, sections: 5, blanks: 12 })
    expect(screen.getByText('12 blanks in 5 sections')).toBeTruthy()
    const user = userEvent.setup()
    await user.click(screen.getByRole('link', { name: 'Review the handout' }))
    expect(await screen.findByText('review page')).toBeTruthy()
  })

  it('says so when there is no handout, and has no review link', () => {
    mount(null)
    expect(screen.getByText('No handout yet.')).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Review the handout' })).toBeNull()
  })

  it('uses the singular for one blank in one section', () => {
    mount({ version: 1, sections: 1, blanks: 1 })
    expect(screen.getByText('1 blank in 1 section')).toBeTruthy()
  })

  it('removes the handout after a second click, and reports none', async () => {
    let deleted = false
    server.use(http.delete(URL_H, () => { deleted = true; return new HttpResponse(null, { status: 204 }) }))
    const onChange = mount({ version: 1, sections: 2, blanks: 2 })
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Remove handout' }))
    expect(deleted).toBe(false)
    await user.click(screen.getByRole('button', { name: 'Yes, remove it' }))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(null))
    expect(deleted).toBe(true)
  })

  it('shows the server reason when the handout cannot be removed', async () => {
    server.use(http.delete(URL_H, () => HttpResponse.json({ detail: 'Students have answered it.' }, { status: 409 })))
    const onChange = mount({ version: 1, sections: 2, blanks: 2 })
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Remove handout' }))
    await user.click(screen.getByRole('button', { name: 'Yes, remove it' }))
    expect((await screen.findByRole('alert')).textContent).toBe('Students have answered it.')
    expect(onChange).not.toHaveBeenCalled()
  })
})
