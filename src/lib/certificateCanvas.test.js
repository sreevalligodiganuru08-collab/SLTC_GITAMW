import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  align, distribute, duplicateElements, group, laurelGeometry, layoutText, publishProblems, qrSquare,
  reorder, resolveText, snapBox, starPoints, ungroup, withGroupMembers,
} from './certificateCanvas.js'

// Generated from the Python renderer (backend/sltc_portal/certificate_canvas.py) with the real fonts.
const parity = JSON.parse(readFileSync(new URL('./fixtures/certificateCanvasParity.json', import.meta.url), 'utf8'))

test('text wraps and shrinks exactly like the PDF renderer', () => {
  for (const item of parity.cases) {
    const metrics = parity.metrics[item.element.font]
    const result = layoutText(metrics, item.element, item.text)
    assert.equal(result.size, item.size, `${item.element.font} ${item.element.w}x${item.element.h}: ${item.text.slice(0, 30)}`)
    assert.deepEqual(result.lines, item.lines)
  }
})

test('laurel and star geometry match the renderer', () => {
  for (const laurel of parity.laurels) {
    const result = laurelGeometry(laurel.element)
    result.stem.forEach(([x, y], index) => {
      assert.ok(Math.abs(x - laurel.stem[index][0]) < 1e-6 && Math.abs(y - laurel.stem[index][1]) < 1e-6)
    })
    result.leaves.forEach((leaf, index) => leaf.forEach((value, k) => assert.ok(Math.abs(value - laurel.leaves[index][k]) < 1e-6)))
  }
  for (const star of parity.stars) {
    starPoints(star.element).forEach(([x, y], index) => {
      assert.ok(Math.abs(x - star.points[index][0]) < 1e-6 && Math.abs(y - star.points[index][1]) < 1e-6)
    })
  }
})

test('placeholders resolve and empty field lines disappear', () => {
  assert.equal(resolveText('Hello {{recipient_name}}', { recipient_name: 'Aanya' }), 'Hello Aanya')
  assert.equal(resolveText('{{achievement}}\n{{dates}}', { achievement: '', dates: 'Event dates: 1 March 2027' }), 'Event dates: 1 March 2027')
  assert.equal(resolveText('{{unknown}}', {}), '{{unknown}}')
})

const page = { width: 841.89, height: 595.28 }
const el = (id, x, y, w = 100, h = 40, extra = {}) => ({ id, type: 'shape', x, y, w, h, rotation: 0, opacity: 1, hidden: false, locked: false, group: '', ...extra })

test('align and distribute', () => {
  const items = [el('a', 10, 10), el('b', 300, 50), el('c', 100, 200)]
  const left = align(items, ['a', 'b', 'c'], 'left', page)
  assert.deepEqual(left.map((item) => item.x), [10, 10, 10])
  const centred = align([el('a', 10, 10)], ['a'], 'center', page)
  assert.equal(centred[0].x, Math.round((page.width / 2 - 50) * 1000) / 1000)
  const spread = distribute([el('a', 0, 0), el('b', 150, 0), el('c', 500, 0)], ['a', 'b', 'c'], 'horizontal')
  assert.equal(spread[1].x, 250)
  assert.equal(align([el('a', 10, 10, 100, 40, { locked: true })], ['a'], 'center', page)[0].x, 10)
})

test('snapping to guides and grid', () => {
  const snapped = snapBox({ x: page.width / 2 - 52, y: 97, w: 100, h: 40 }, [], page, { threshold: 4 })
  assert.equal(snapped.x, page.width / 2 - 50)
  assert.ok(snapped.guides.some((guide) => guide.axis === 'x'))
  const grid = snapBox({ x: 203, y: 207, w: 10, h: 10 }, [], page, { grid: 10, guides: false })
  assert.deepEqual([grid.x, grid.y], [200, 210])
  const toOther = snapBox({ x: 298, y: 150, w: 50, h: 20 }, [el('o', 100, 300, 200, 40)], page, { threshold: 4 })
  assert.equal(toOther.x, 300)
})

test('layer order, groups and duplicates', () => {
  const items = [el('a', 0, 0), el('b', 0, 0), el('c', 0, 0)]
  assert.deepEqual(reorder(items, ['a'], 'front').map((item) => item.id), ['b', 'c', 'a'])
  assert.deepEqual(reorder(items, ['c'], 'back').map((item) => item.id), ['c', 'a', 'b'])
  assert.deepEqual(reorder(items, ['a'], 'forward').map((item) => item.id), ['b', 'a', 'c'])
  assert.deepEqual(reorder(items, ['c'], 'backward').map((item) => item.id), ['a', 'c', 'b'])
  const grouped = group(items, ['a', 'b'], 'g1')
  assert.deepEqual(withGroupMembers(grouped, ['a']), ['a', 'b'])
  assert.deepEqual(ungroup(grouped, ['b']).map((item) => item.group), ['', '', ''])
  let n = 0
  const copies = duplicateElements(grouped, ['a', 'b'], () => `n${++n}`)
  assert.equal(copies.length, 2)
  assert.equal(copies[0].group, copies[1].group)
  assert.notEqual(copies[0].group, 'g1')
  assert.equal(copies[0].x, 12)
})

test('publication requires a real QR, the certificate ID and the participant name', () => {
  const limits = { qr_min: 56, id_min_size: 7 }
  const base = { page, elements: [] }
  assert.equal(publishProblems(base, limits).length, 3)
  const qr = { ...el('q', 700, 450, 72, 87.2), type: 'qr', label: 'Scan to verify', labelSize: 8 }
  assert.equal(qrSquare(qr), 72)
  const id = { ...el('i', 100, 540, 400, 16), type: 'text', text: 'Certificate ID: {{certificate_id}}', size: 9.5, minSize: 7.5 }
  const name = { ...el('n', 100, 280, 600, 60), type: 'text', text: '{{recipient_name}}', size: 40, minSize: 22 }
  assert.deepEqual(publishProblems({ page, elements: [qr, id, name] }, limits), [])
  assert.ok(publishProblems({ page, elements: [{ ...qr, hidden: true }, id, name] }, limits)[0].includes('QR'))
  assert.ok(publishProblems({ page, elements: [{ ...qr, w: 40, h: 55 }, id, name] }, limits)[0].includes('at least'))
  assert.ok(publishProblems({ page, elements: [qr, { ...id, x: 700 }, name] }, limits).some((problem) => problem.includes('onto the page')))
})
