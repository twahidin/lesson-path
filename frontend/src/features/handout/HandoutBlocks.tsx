import { Fragment, type ReactNode } from 'react'
import { BASE } from '../../lib/api'
import '../../styles/handout.css'
import type { HBlock, HRun } from './types'

interface Props {
  blocks: HBlock[]
  /** What stands in place of a blank run: the teacher's button, the student's input. */
  renderBlank(blankId: number): ReactNode
  /** Wrap each text run in `<span data-run={id}>`, so a selection can be traced to its run. */
  markRuns?: boolean
}

type ListItem = Extract<HBlock, { t: 'li' }>
interface ListNode { ordered: boolean; items: { block: ListItem; children: ListNode[] }[] }

/** Reads the list that starts at `items[i]` (at that item's level) and stops at the first item that
 *  is shallower, or at the same level but of the other kind. Nested lists hang off the item above. */
function buildList(items: ListItem[], start: number): { node: ListNode; next: number } {
  const level = items[start].level
  const node: ListNode = { ordered: items[start].ordered, items: [] }
  let i = start
  while (i < items.length && items[i].level === level && items[i].ordered === node.ordered) {
    const entry = { block: items[i], children: [] as ListNode[] }
    i += 1
    while (i < items.length && items[i].level > level) {
      const child = buildList(items, i)
      entry.children.push(child.node)
      i = child.next
    }
    node.items.push(entry)
  }
  return { node, next: i }
}

/** The handout's blocks as a read-only document. Text is only ever rendered as text. */
export default function HandoutBlocks({ blocks, renderBlank, markRuns = false }: Props) {
  function runs(list: HRun[]): ReactNode {
    return list.map((run, i) => {
      if ('blank' in run) return <Fragment key={i}>{renderBlank(run.blank)}</Fragment>
      if ('br' in run) return <br key={i} />
      let text: ReactNode = run.text
      if (run.code) text = <code>{text}</code>
      if (run.i) text = <em>{text}</em>
      if (run.b) text = <strong>{text}</strong>
      return markRuns ? <span key={i} data-run={run.id}>{text}</span> : <Fragment key={i}>{text}</Fragment>
    })
  }

  function list(node: ListNode, key: number): ReactNode {
    const Tag = node.ordered ? 'ol' : 'ul'
    return (
      <Tag key={key} className="hb-list">
        {node.items.map((item, i) => (
          <li key={i}>
            {runs(item.block.runs)}
            {item.children.map((c, j) => list(c, j))}
          </li>
        ))}
      </Tag>
    )
  }

  const out: ReactNode[] = []
  for (let i = 0; i < blocks.length; i += 1) {
    const b = blocks[i]
    switch (b.t) {
      case 'p': out.push(<p key={i}>{runs(b.runs)}</p>); break
      case 'h': out.push(<h3 key={i} className="hb-h">{runs(b.runs)}</h3>); break
      case 'code': out.push(<pre key={i} className="hb-code"><code>{runs(b.runs)}</code></pre>); break
      case 'img': out.push(<img key={i} className="hb-img" src={`${BASE}${b.src}`} alt={b.alt} />); break
      case 'table':
        out.push(
          <table key={i} className="hb-table">
            <tbody>
              {b.rows.map((row, r) => (
                <tr key={r}>{row.map((cell, c) => <td key={c}>{runs(cell)}</td>)}</tr>
              ))}
            </tbody>
          </table>,
        )
        break
      case 'li': {
        const items: ListItem[] = []
        let j = i
        while (j < blocks.length && blocks[j].t === 'li') { items.push(blocks[j] as ListItem); j += 1 }
        for (let k = 0; k < items.length;) {
          const built = buildList(items, k)
          out.push(list(built.node, out.length))
          k = built.next
        }
        i = j - 1
        break
      }
    }
  }
  return <div className="hb">{out}</div>
}
