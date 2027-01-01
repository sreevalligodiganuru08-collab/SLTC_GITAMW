// Shared logic for the canvas certificate editor. Text layout, laurel/star geometry, signature
// columns and the QR square mirror backend/sltc_portal/certificate_canvas.py exactly, using the
// same font advance widths the server publishes, so the editor shows what the PDF prints.

export const PLACEHOLDER = /\{\{\s*([a-z_]+)\s*\}\}/g

// ---------------------------------------------------------------- text

export function charWidth(metrics, ch) {
  const value = metrics.widths[ch]
  return value === undefined ? metrics.missing : value
}

export function textWidth(metrics, text, size, tracking) {
  if (!text) return 0
  let sum = 0
  for (const ch of text) sum += charWidth(metrics, ch)
  return (sum * size) / 1000 + tracking * size * ([...text].length - 1)
}

export function wrap(metrics, text, size, width, tracking) {
  const lines = []
  for (const paragraph of String(text).split('\n')) {
    const words = paragraph.split(' ').filter((word) => word !== '')
    if (!words.length) { lines.push(''); continue }
    let current = ''
    for (const word of words) {
      const candidate = current ? `${current} ${word}` : word
      if (!current || textWidth(metrics, candidate, size, tracking) <= width + 0.01) current = candidate
      else { lines.push(current); current = word }
    }
    lines.push(current)
  }
  return lines
}

// The largest size from element.size down to element.minSize (0.5 pt steps) whose lines fit the box.
export function layoutText(metrics, element, rawText) {
  const text = element.transform === 'upper' ? rawText.toUpperCase() : rawText
  let size = element.size
  const { minSize, tracking, lineHeight, w, h } = element
  for (;;) {
    const lines = wrap(metrics, text, size, w, tracking)
    const widest = Math.max(0, ...lines.map((line) => textWidth(metrics, line, size, tracking)))
    if ((lines.length * size * lineHeight <= h + 0.01 && widest <= w + 0.01) || size <= minSize) return { size, lines }
    size = Math.max(minSize, size - 0.5)
  }
}

// Line positions (element-local, y down) exactly as the renderer places them.
export function textLines(metrics, element, rawText, ascent = 0.8) {
  const { size, lines } = layoutText(metrics, element, rawText)
  const box = size * element.lineHeight
  const block = box * lines.length
  const offset = element.valign === 'top' ? 0 : element.valign === 'bottom' ? element.h - block : (element.h - block) / 2
  return {
    size,
    lines: lines.map((line, index) => {
      const width = textWidth(metrics, line, size, element.tracking)
      const x = element.align === 'left' ? 0 : element.align === 'right' ? element.w - width : (element.w - width) / 2
      return { text: line, x, baseline: offset + index * box + (box - size) / 2 + size * ascent, width }
    }),
  }
}

// Fill in {{fields}}. A line left blank only because its fields are empty is dropped (as in the PDF).
export function resolveText(text, values) {
  const lines = []
  for (const line of String(text || '').split('\n')) {
    const resolved = line.replace(PLACEHOLDER, (match, key) => (key in values ? String(values[key]) : match))
    if (resolved.trim() || !new RegExp(PLACEHOLDER.source).test(line)) lines.push(resolved)
  }
  return lines.join('\n')
}

export function placeholdersIn(text) {
  return new Set([...String(text || '').matchAll(PLACEHOLDER)].map((match) => match[1]))
}

// ---------------------------------------------------------------- geometry shared with the renderer

export function starPoints(element) {
  const count = element.starPoints
  const inner = element.innerRatio
  const rx = element.w / 2
  const ry = element.h / 2
  const points = []
  for (let index = 0; index < count * 2; index += 1) {
    const angle = -Math.PI / 2 + (index * Math.PI) / count
    const radius = index % 2 === 0 ? 1 : inner
    points.push([rx + Math.cos(angle) * rx * radius, ry + Math.sin(angle) * ry * radius])
  }
  return points
}

export function laurelGeometry(element) {
  const { w, h } = element
  const cx = w * 0.97
  const cy = h * 0.5
  const rx = w * 0.9
  const ry = h * 0.47
  const start = (80 * Math.PI) / 180
  const end = (280 * Math.PI) / 180
  const steps = 24
  let stem = []
  for (let index = 0; index <= steps; index += 1) {
    const angle = start + ((end - start) * index) / steps
    stem.push([cx + rx * Math.cos(angle), cy + ry * Math.sin(angle)])
  }
  let leaves = []
  const count = element.leaves
  const length = Math.min(w, h) * 0.2
  for (let index = 0; index < count; index += 1) {
    const t = (index + 0.6) / (count + 0.2)
    const angle = start + (end - start) * t
    const px = cx + rx * Math.cos(angle)
    const py = cy + ry * Math.sin(angle)
    const tangent = (Math.atan2(ry * Math.cos(angle), -rx * Math.sin(angle)) * 180) / Math.PI + 180
    const scale = 1.05 - 0.45 * Math.abs(t - 0.45)
    for (const side of [-1, 1]) {
      const leafAngle = tangent + side * 38
      const offset = length * 0.42 * scale
      leaves.push([px + Math.cos((leafAngle * Math.PI) / 180) * offset, py + Math.sin((leafAngle * Math.PI) / 180) * offset, length * scale, length * 0.34 * scale, leafAngle])
    }
  }
  if (element.direction === 'right') {
    stem = stem.map(([x, y]) => [w - x, y])
    leaves = leaves.map(([x, y, l, lw, a]) => [w - x, y, l, lw, 180 - a])
  }
  return { stem, leaves }
}

export function qrSquare(element) {
  const labelSpace = element.label ? element.labelSize * 1.9 : 0
  return Math.max(0, Math.min(element.w, element.h - labelSpace))
}

export function signatureColumns(element, count) {
  const columns = Math.max(1, Math.min(count, 6))
  const slot = element.w / columns
  return Array.from({ length: columns }, (_, index) => [slot * index, slot])
}

// ---------------------------------------------------------------- boxes, alignment, snapping

export function rotatedBounds(element) {
  const { x, y, w, h } = element
  const angle = ((element.rotation || 0) * Math.PI) / 180
  if (!angle) return { x, y, w, h }
  const cos = Math.abs(Math.cos(angle))
  const sin = Math.abs(Math.sin(angle))
  const bw = w * cos + h * sin
  const bh = w * sin + h * cos
  return { x: x + (w - bw) / 2, y: y + (h - bh) / 2, w: bw, h: bh }
}

export function unionBounds(elements) {
  if (!elements.length) return null
  const boxes = elements.map(rotatedBounds)
  const x0 = Math.min(...boxes.map((box) => box.x))
  const y0 = Math.min(...boxes.map((box) => box.y))
  const x1 = Math.max(...boxes.map((box) => box.x + box.w))
  const y1 = Math.max(...boxes.map((box) => box.y + box.h))
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 }
}

// Align selected elements to each other (or to the page when only one is selected).
export function align(elements, ids, mode, page) {
  const chosen = elements.filter((element) => ids.includes(element.id) && !element.locked)
  if (!chosen.length) return elements
  const target = chosen.length === 1 ? { x: 0, y: 0, w: page.width, h: page.height } : unionBounds(chosen)
  return elements.map((element) => {
    if (!chosen.includes(element)) return element
    const box = rotatedBounds(element)
    let dx = 0
    let dy = 0
    if (mode === 'left') dx = target.x - box.x
    if (mode === 'center') dx = target.x + target.w / 2 - (box.x + box.w / 2)
    if (mode === 'right') dx = target.x + target.w - (box.x + box.w)
    if (mode === 'top') dy = target.y - box.y
    if (mode === 'middle') dy = target.y + target.h / 2 - (box.y + box.h / 2)
    if (mode === 'bottom') dy = target.y + target.h - (box.y + box.h)
    return { ...element, x: round(element.x + dx), y: round(element.y + dy) }
  })
}

// Spread three or more elements so the gaps between them are equal.
export function distribute(elements, ids, axis) {
  const chosen = elements.filter((element) => ids.includes(element.id) && !element.locked)
  if (chosen.length < 3) return elements
  const key = axis === 'horizontal' ? 'x' : 'y'
  const size = axis === 'horizontal' ? 'w' : 'h'
  const sorted = [...chosen].sort((a, b) => rotatedBounds(a)[key] - rotatedBounds(b)[key])
  const boxes = sorted.map(rotatedBounds)
  const start = boxes[0][key]
  const end = boxes[boxes.length - 1][key] + boxes[boxes.length - 1][size]
  const total = boxes.reduce((sum, box) => sum + box[size], 0)
  const gap = (end - start - total) / (sorted.length - 1)
  const moves = new Map()
  let cursor = start
  sorted.forEach((element, index) => {
    moves.set(element.id, cursor - boxes[index][key])
    cursor += boxes[index][size] + gap
  })
  return elements.map((element) => (moves.has(element.id) ? { ...element, [key]: round(element[key] + moves.get(element.id)) } : element))
}

// Snap a moving box to the grid, the page's edges and centre, and the other elements' edges and centres.
export function snapBox(box, others, page, { grid = 0, guides = true, threshold = 4 } = {}) {
  let { x, y } = box
  const found = []
  if (guides) {
    const xs = [0, page.width / 2, page.width]
    const ys = [0, page.height / 2, page.height]
    for (const other of others) {
      const b = rotatedBounds(other)
      xs.push(b.x, b.x + b.w / 2, b.x + b.w)
      ys.push(b.y, b.y + b.h / 2, b.y + b.h)
    }
    const bestX = bestSnap([box.x, box.x + box.w / 2, box.x + box.w], xs, threshold)
    const bestY = bestSnap([box.y, box.y + box.h / 2, box.y + box.h], ys, threshold)
    if (bestX) { x += bestX.delta; found.push({ axis: 'x', at: bestX.target }) }
    if (bestY) { y += bestY.delta; found.push({ axis: 'y', at: bestY.target }) }
    if (bestX && bestY) return { x: round(x), y: round(y), guides: found }
  }
  if (grid > 0) {
    if (!found.some((guide) => guide.axis === 'x')) x = Math.round(x / grid) * grid
    if (!found.some((guide) => guide.axis === 'y')) y = Math.round(y / grid) * grid
  }
  return { x: round(x), y: round(y), guides: found }
}

function bestSnap(edges, targets, threshold) {
  let best = null
  for (const edge of edges) {
    for (const target of targets) {
      const delta = target - edge
      if (Math.abs(delta) <= threshold && (!best || Math.abs(delta) < Math.abs(best.delta))) best = { delta, target }
    }
  }
  return best
}

// ---------------------------------------------------------------- layers and groups

export function reorder(elements, ids, mode) {
  const chosen = elements.filter((element) => ids.includes(element.id))
  const rest = elements.filter((element) => !ids.includes(element.id))
  if (!chosen.length) return elements
  if (mode === 'front') return [...rest, ...chosen]
  if (mode === 'back') return [...chosen, ...rest]
  const result = [...elements]
  const order = mode === 'forward' ? [...result.keys()].reverse() : [...result.keys()]
  for (const index of order) {
    if (!ids.includes(result[index].id)) continue
    const swap = mode === 'forward' ? index + 1 : index - 1
    if (swap < 0 || swap >= result.length || ids.includes(result[swap].id)) continue
    ;[result[index], result[swap]] = [result[swap], result[index]]
  }
  return result
}

export function withGroupMembers(elements, ids) {
  const groups = new Set(elements.filter((element) => ids.includes(element.id) && element.group).map((element) => element.group))
  return elements.filter((element) => ids.includes(element.id) || (element.group && groups.has(element.group))).map((element) => element.id)
}

export function group(elements, ids, groupId) {
  if (ids.length < 2) return elements
  return elements.map((element) => (ids.includes(element.id) ? { ...element, group: groupId } : element))
}

export function ungroup(elements, ids) {
  const groups = new Set(elements.filter((element) => ids.includes(element.id)).map((element) => element.group).filter(Boolean))
  return elements.map((element) => (groups.has(element.group) ? { ...element, group: '' } : element))
}

export function duplicateElements(elements, ids, makeId, offset = 12) {
  const groupMap = new Map()
  const copies = elements.filter((element) => ids.includes(element.id)).map((element) => {
    let groupId = ''
    if (element.group) {
      if (!groupMap.has(element.group)) groupMap.set(element.group, makeId())
      groupId = groupMap.get(element.group)
    }
    return { ...structuredCloneSafe(element), id: makeId(), x: round(element.x + offset), y: round(element.y + offset), locked: false, group: groupId }
  })
  return copies
}

function structuredCloneSafe(value) {
  return JSON.parse(JSON.stringify(value))
}

// ---------------------------------------------------------------- publication rules (mirror of publish_problems)

export function publishProblems(doc, limits) {
  const page = doc.page
  const problems = []
  const visible = doc.elements.filter((element) => !element.hidden)
  const inside = (element) => {
    const box = rotatedBounds(element)
    return box.x >= 0 && box.y >= 0 && box.x + box.w <= page.width && box.y + box.h <= page.height
  }
  const qrs = visible.filter((element) => element.type === 'qr')
  if (!qrs.length) problems.push('Add the verification QR code (it is required on every certificate).')
  for (const element of qrs) {
    if (qrSquare(element) < limits.qr_min) problems.push(`Make the QR code at least ${Math.round(limits.qr_min)} pt (about 2 cm) wide so it scans reliably.`)
    if (element.opacity < 1) problems.push('The QR code must be fully opaque.')
    if (!inside(element)) problems.push('Move the QR code fully onto the page.')
  }
  const ids = visible.filter((element) => element.type === 'text' && placeholdersIn(element.text).has('certificate_id'))
  if (!ids.length) problems.push('Add the certificate ID (a text element containing {{certificate_id}}).')
  for (const element of ids) {
    if (element.size < limits.id_min_size || element.minSize < limits.id_min_size) problems.push(`Use at least ${limits.id_min_size} pt for the certificate ID.`)
    if (element.opacity < 0.6) problems.push('The certificate ID is too faint.')
    if (!inside(element)) problems.push('Move the certificate ID fully onto the page.')
  }
  if (!visible.some((element) => element.type === 'text' && placeholdersIn(element.text).has('recipient_name'))) {
    problems.push('Add the participant name (a text element containing {{recipient_name}}).')
  }
  return [...new Set(problems)]
}

export function round(value) {
  return Math.round(value * 1000) / 1000
}
