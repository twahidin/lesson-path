import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { BASE } from '../../lib/api'
import HandoutBlocks from './HandoutBlocks'
import type { HBlock } from './types'

const blank = (id: number) => <button type="button">Blank {id}</button>
const show = (blocks: HBlock[], markRuns = false) =>
  render(<HandoutBlocks blocks={blocks} renderBlank={blank} markRuns={markRuns} />)

describe('HandoutBlocks', () => {
  it('groups consecutive list items into ordered and unordered lists, nesting by level', () => {
    const { container } = show([
      { t: 'li', ordered: true, level: 0, runs: [{ id: 1, text: 'First' }] },
      { t: 'li', ordered: false, level: 1, runs: [{ id: 2, text: 'Nested' }] },
      { t: 'li', ordered: true, level: 0, runs: [{ id: 3, text: 'Second' }] },
      { t: 'p', runs: [{ id: 4, text: 'Between' }] },
      { t: 'li', ordered: false, level: 0, runs: [{ id: 5, text: 'Bullet' }] },
    ])
    const lists = container.querySelectorAll('ol, ul')
    expect(lists).toHaveLength(3)
    const top = container.querySelector('ol')!
    expect(within(top).getAllByRole('listitem').map((li) => li.firstChild?.textContent))
      .toEqual(['First', 'Nested', 'Second'])
    const nested = top.querySelector('ol > li > ul')!
    expect(nested.textContent).toBe('Nested')
    expect(top.querySelectorAll(':scope > li')).toHaveLength(2)
    expect(container.querySelector('ul:not(ol ul)')!.textContent).toBe('Bullet')
  })

  it('renders a blank inside a table cell through renderBlank', () => {
    show([{ t: 'table', rows: [[[{ id: 1, text: 'Term' }], [{ id: 2, text: 'is ' }, { blank: 9 }]]] }])
    const cells = screen.getAllByRole('cell')
    expect(cells).toHaveLength(2)
    expect(within(cells[1]).getByRole('button', { name: 'Blank 9' })).toBeTruthy()
    expect(cells[0].textContent).toBe('Term')
  })

  it('shows markup in a text run literally', () => {
    const { container } = show([{ t: 'p', runs: [{ id: 1, text: '<b>x</b>' }] }])
    expect(container.querySelector('b')).toBeNull()
    expect(screen.getByText('<b>x</b>')).toBeTruthy()
  })

  it('gives an image its alt text and the API base', () => {
    show([{ t: 'img', src: '/api/files/abc', alt: 'A loop diagram' }])
    const img = screen.getByAltText('A loop diagram')
    expect(img.getAttribute('src')).toBe(`${BASE}/api/files/abc`)
  })

  it('renders code in pre and code, headings and line breaks', () => {
    const { container } = show([
      { t: 'code', runs: [{ id: 1, text: 'for i in x:' }, { br: true }, { id: 2, text: '  pass' }] },
      { t: 'h', runs: [{ id: 3, text: 'Title' }] },
    ])
    expect(container.querySelector('pre > code')!.textContent).toBe('for i in x:  pass')
    expect(container.querySelector('pre br')).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'Title' })).toBeTruthy()
  })

  it('styles bold, italic and code runs', () => {
    const { container } = show([{ t: 'p', runs: [
      { id: 1, text: 'b', b: true }, { id: 2, text: 'i', i: true }, { id: 3, text: 'c', code: true },
    ] }])
    expect(container.querySelector('strong')!.textContent).toBe('b')
    expect(container.querySelector('em')!.textContent).toBe('i')
    expect(container.querySelector('p code')!.textContent).toBe('c')
  })

  it('marks each text run with data-run only when asked', () => {
    const blocks: HBlock[] = [{ t: 'p', runs: [{ id: 7, text: 'a', b: true }, { blank: 1 }, { id: 8, text: 'b' }] }]
    const marked = show(blocks, true)
    expect([...marked.container.querySelectorAll('[data-run]')].map((e) => e.getAttribute('data-run')))
      .toEqual(['7', '8'])
    expect(marked.container.querySelector('[data-run="7"]')!.textContent).toBe('a')
    marked.unmount()
    const plain = show(blocks)
    expect(plain.container.querySelector('[data-run]')).toBeNull()
  })
})
