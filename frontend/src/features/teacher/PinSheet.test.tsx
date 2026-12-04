import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ORIGIN, server } from '../../test/msw'
import PinSheet from './PinSheet'

function mount(students: object[]) {
  server.use(http.get(`${ORIGIN}/api/teacher/classes/7`, () =>
    HttpResponse.json({ id: 7, name: '3A', code: 'K7M2PQ', students })))
  return render(
    <MemoryRouter initialEntries={['/teacher/classes/7/pins']}>
      <Routes><Route path="/teacher/classes/:cid/pins" element={<PinSheet />} /></Routes>
    </MemoryRouter>,
  )
}

const row = (id: number, name: string, pin: string) =>
  ({ id, name, student_ref: '', pin, locked_until: null, locked: false })

afterEach(() => vi.restoreAllMocks())

describe('PinSheet', () => {
  it('shows the class name, the code once, the address line and every name with its PIN, sorted by name', async () => {
    mount([row(1, 'Ben Lim', '2222'), row(2, 'Aisha Tan', '1111'), row(3, 'cara ng', '0042')])
    expect(await screen.findByRole('heading', { name: '3A' })).toBeTruthy()
    expect(screen.getAllByText('K7M2PQ')).toHaveLength(1)
    expect(screen.getByText(`Go to ${window.location.origin} and type this code`)).toBeTruthy()
    const body = screen.getAllByRole('row').slice(1)
    expect(body.map((r) => within(r).getAllByRole('cell').map((c) => c.textContent))).toEqual([
      ['Aisha Tan', '1111'], ['Ben Lim', '2222'], ['cara ng', '0042'],
    ])
  })

  it('prints from the Print button, which is hidden in print', async () => {
    const print = vi.spyOn(window, 'print').mockImplementation(() => {})
    mount([row(1, 'Ben Lim', '2222')])
    const button = await screen.findByRole('button', { name: 'Print' })
    expect(button.closest('.no-print')).not.toBeNull()
    await userEvent.setup().click(button)
    expect(print).toHaveBeenCalledTimes(1)
  })

  it('says so when the class has no students', async () => {
    mount([])
    expect(await screen.findByText('No students yet.')).toBeTruthy()
  })
})
