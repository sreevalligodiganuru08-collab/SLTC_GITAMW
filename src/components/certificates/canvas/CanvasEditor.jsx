import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  AlignCenterHorizontal, AlignCenterVertical, AlignEndHorizontal, AlignEndVertical, AlignStartHorizontal, AlignStartVertical,
  ArrowLeft, ArrowDownToLine, ArrowUpToLine, ChevronDown, ChevronUp, Circle, ClipboardPaste, Copy, Download, Eye, EyeOff, Grid3x3,
  Group, ImagePlus, Layers, Lock, LockOpen, Magnet, Maximize, Minus, PenLine, Plus, QrCode, Redo2, Save, Scissors, Send, Shapes,
  Square, Star, Trash2, Type, Undo2, Ungroup, AlertTriangle, CheckCircle2, StretchHorizontal, StretchVertical, Slash, Hexagon, Sprout,
} from 'lucide-react'
import { portalApi, portalBlob } from '../../../lib/portalApi.js'
import {
  align, distribute, duplicateElements, group, publishProblems, reorder, rotatedBounds, round, snapBox, ungroup, unionBounds, withGroupMembers,
} from '../../../lib/certificateCanvas.js'
import { CanvasElement, assetUrl } from './CanvasArtwork.jsx'
import './canvasEditor.css'

// A Canva/PowerPoint-style editor for canvas certificate designs. Every element is independent
// (text, image, shape, QR, signatures). Coordinates are PDF points from the top-left corner, the
// same numbers the server renders, so the canvas, the preview and the issued PDF agree.

const CATEGORY_LABELS = { course: 'Courses', bootcamp: 'Bootcamps', hackathon: 'Hackathons' }
const TYPE_LABELS = { text: 'Text', image: 'Image', shape: 'Shape', qr: 'QR code', signatures: 'Signatures' }
const HISTORY_LIMIT = 100
const CLIPBOARD_KEY = 'sltc-canvas-clipboard'
let clipboardMemory = ''
const newId = () => `e${Math.random().toString(36).slice(2, 10)}`

const SHAPE_LABELS = { rect: 'Rectangle', ellipse: 'Ellipse', line: 'Line', polygon: 'Polygon', star: 'Star / seal', laurel: 'Laurel' }

function elementLabel(element) {
  if (element.name) return element.name
  if (element.type === 'text') return element.text.replace(/\s+/g, ' ').slice(0, 40) || 'Text'
  if (element.type === 'shape') return SHAPE_LABELS[element.shape] || 'Shape'
  if (element.type === 'image') return element.src === 'asset:college-logo' ? 'College emblem' : element.src === 'asset:sltc-logo' ? 'SLTC logo' : 'Image'
  return TYPE_LABELS[element.type]
}

const mandatory = (element) => element.type === 'qr' || (element.type === 'text' && /\{\{\s*certificate_id\s*\}\}/.test(element.text))

// ---------------------------------------------------------------- history

function useHistory(initial) {
  const [state, setState] = useState({ past: [], present: initial, future: [] })
  const set = useCallback((update, { record = true } = {}) => {
    setState((current) => {
      const next = typeof update === 'function' ? update(current.present) : update
      if (next === current.present) return current
      if (!record) return { ...current, present: next }
      return { past: [...current.past, current.present].slice(-HISTORY_LIMIT), present: next, future: [] }
    })
  }, [])
  // Save the current state as an undo step without changing it (before a drag starts).
  const checkpoint = useCallback((snapshot) => {
    setState((current) => ({ past: [...current.past, snapshot].slice(-HISTORY_LIMIT), present: current.present, future: [] }))
  }, [])
  const undo = useCallback(() => setState((current) => current.past.length ? {
    past: current.past.slice(0, -1), present: current.past[current.past.length - 1], future: [current.present, ...current.future],
  } : current), [])
  const redo = useCallback(() => setState((current) => current.future.length ? {
    past: [...current.past, current.present], present: current.future[0], future: current.future.slice(1),
  } : current), [])
  return { doc: state.present, set, checkpoint, undo, redo, canUndo: state.past.length > 0, canRedo: state.future.length > 0 }
}

// ---------------------------------------------------------------- fonts

const fontLoads = new Map() // family -> load promise, shared by every editor instance

function useCanvasFonts(fonts) {
  const [ready, setReady] = useState(false)
  useEffect(() => {
    let cancelled = false
    const loads = Object.entries(fonts).map(([key, info]) => {
      if (!fontLoads.has(info.family)) {
        const face = new FontFace(info.family, `url(/api/certificate-canvas/fonts/${key}.ttf)`)
        fontLoads.set(info.family, face.load().then((loaded) => { document.fonts.add(loaded) }))
      }
      return fontLoads.get(info.family)
    })
    Promise.allSettled(loads).then(() => { if (!cancelled) setReady(true) })
    return () => { cancelled = true }
  }, [fonts])
  return ready
}

// ---------------------------------------------------------------- element factories

function factories(page, options) {
  const cx = (w) => round((page.width - w) / 2)
  const cy = (h) => round((page.height - h) / 2)
  const base = (type, w, h, extra) => ({ id: newId(), type, name: '', x: cx(w), y: cy(h), w, h, rotation: 0, opacity: 1, hidden: false, locked: false, group: '', ...extra })
  const text = (extra) => base('text', extra.w || 360, extra.h || 40, {
    text: 'Text', font: 'inter', size: 16, minSize: 8, color: '#102A52', align: 'center', valign: 'middle', tracking: 0, lineHeight: 1.2, transform: 'none', role: '', ...extra,
  })
  return {
    heading: () => text({ text: 'Certificate Heading', font: 'playfair-bold', size: 34, minSize: 16, w: 520, h: 52, role: 'title' }),
    body: () => text({ text: 'Add a line of text', font: 'inter', size: 13, minSize: 8, w: 420, h: 40 }),
    field: (key) => text({
      text: `{{${key}}}`, role: key,
      ...(key === 'recipient_name' ? { font: 'greatvibes', size: 46, minSize: 20, w: 600, h: 62, color: '#102A52' } : { w: 480, h: 36 }),
    }),
    idLine: () => text({ text: 'Certificate ID: {{certificate_id}}  ·  Issued {{issue_date}}', font: 'inter', size: 9.5, minSize: 7.5, w: 460, h: 16, color: '#3B4A63', role: 'footer' }),
    shape: (shape) => base('shape', shape === 'line' ? 240 : shape === 'laurel' ? 62 : 120, shape === 'line' ? 6 : shape === 'laurel' ? 94 : 120, {
      shape, fill: shape === 'line' ? '' : shape === 'laurel' ? '#C99A35' : shape === 'star' ? '#C99A35' : '', stroke: shape === 'laurel' ? '#C99A35' : shape === 'star' ? '' : '#C99A35',
      strokeWidth: shape === 'line' ? 1.2 : shape === 'laurel' ? 1 : 1.4, radius: 0, double: false, dash: false,
      points: shape === 'polygon' ? [[0.5, 0], [1, 0.5], [0.5, 1], [0, 0.5]] : null, starPoints: shape === 'star' ? 16 : 5, innerRatio: shape === 'star' ? 0.84 : 0.45,
      direction: 'left', leaves: 9,
    }),
    image: (asset) => {
      const natural = asset.natural || [1, 1]
      const h = 90
      const w = round(Math.min(360, Math.max(20, (natural[0] / natural[1]) * h)))
      return base('image', w, h, { src: asset.src, fit: 'contain', crop: null, natural })
    },
    qr: () => {
      const element = base('qr', 80, 95.2, { label: 'Scan to verify', labelSize: 8, labelColor: '#5C6A80', labelFont: 'inter', dark: '#000000', card: true, cardFill: '#FFFFFF', cardStroke: '#C99A35' })
      return { ...element, x: round(page.width - 130), y: round(page.height - 140) }
    },
    signatures: () => ({ ...base('signatures', round(page.width * 0.7), 70, {
      font: 'cormorant-semibold-italic', nameSize: 13, designationFont: 'inter', designationSize: 9, color: '#102A52', mutedColor: '#5C6A80', lineColor: '#C99A35', showLine: true, showImages: true,
    }), y: round(page.height - 160) }),
    options,
  }
}

// ---------------------------------------------------------------- editor

export default function CanvasEditor({ template, initialDesign, options, say, onClose, onSaved }) {
  const history = useHistory(initialDesign)
  const { doc, set: setDoc, checkpoint, undo, redo } = history
  const page = doc.page
  const [name, setName] = useState(template?.name || initialDesign?.meta?.label || 'Untitled certificate')
  const [categories, setCategories] = useState(template?.categories?.length ? template.categories : Object.keys(CATEGORY_LABELS))
  const [saved, setSaved] = useState(template || null)
  const [dirty, setDirty] = useState(!template)
  const [busy, setBusy] = useState('')
  const [selection, setSelection] = useState([])
  const [zoom, setZoom] = useState(1)
  const [mode, setMode] = useState('standard') // standard | long | fields
  const [grid, setGrid] = useState(false)
  const [guidesOn, setGuidesOn] = useState(true)
  const [guides, setGuides] = useState([])
  const [marquee, setMarquee] = useState(null)
  const [menu, setMenu] = useState(null)
  const [editingText, setEditingText] = useState(null)
  const [leftTab, setLeftTab] = useState('elements')
  const [naturals, setNaturals] = useState(() => Object.fromEntries(options.assets.map((asset) => [asset.src, asset.natural])))
  const [uploads, setUploads] = useState([])
  const [spaceDown, setSpaceDown] = useState(false)
  const viewportRef = useRef(null)
  const svgRef = useRef(null)
  const dragRef = useRef(null)
  const docRef = useRef(doc)
  docRef.current = doc
  const fontsReady = useCanvasFonts(options.fonts)
  const make = useMemo(() => factories(page, options), [page, options])

  const elements = doc.elements
  const byId = useMemo(() => new Map(elements.map((element) => [element.id, element])), [elements])
  const selected = selection.map((id) => byId.get(id)).filter(Boolean)
  const single = selected.length === 1 ? selected[0] : null
  const problems = useMemo(() => publishProblems(doc, options.limits), [doc, options.limits])

  const update = useCallback((updater, opts) => { setDoc(updater, opts); setDirty(true) }, [setDoc])
  const updateElements = useCallback((fn, opts) => update((current) => ({ ...current, elements: fn(current.elements) }), opts), [update])
  const patch = useCallback((ids, changes, opts) => updateElements((items) => items.map((element) => (ids.includes(element.id) ? { ...element, ...(typeof changes === 'function' ? changes(element) : changes) } : element)), opts), [updateElements])

  // Image natural sizes (needed to place "contain"/"cover" images exactly like the PDF).
  useEffect(() => {
    for (const element of elements) {
      if (element.type !== 'image' || naturals[element.src]) continue
      if (element.natural) { setNaturals((current) => ({ ...current, [element.src]: element.natural })); continue }
      const image = new Image()
      image.onload = () => setNaturals((current) => ({ ...current, [element.src]: [image.naturalWidth, image.naturalHeight] }))
      image.src = assetUrl(element.src)
    }
  }, [elements, naturals])

  const sample = options.samples[mode === 'long' ? 'long' : 'standard']
  const ctx = useMemo(() => ({
    fonts: options.fonts, values: sample.values, signatories: sample.signatories, qr: options.qr, ascent: options.limits.ascent, naturals, mode,
  }), [options, sample, naturals, mode, fontsReady]) // eslint-disable-line react-hooks/exhaustive-deps

  // ---------------------------------------------------------------- zoom and pan

  const fit = useCallback(() => {
    const viewport = viewportRef.current
    if (!viewport) return
    const scale = Math.min((viewport.clientWidth - 64) / page.width, (viewport.clientHeight - 64) / page.height)
    setZoom(Math.max(0.2, Math.min(4, Math.floor(scale * 100) / 100)))
  }, [page.width, page.height])
  useLayoutEffect(() => { fit() }, [fit])
  useEffect(() => {
    const viewport = viewportRef.current
    if (!viewport) return undefined
    const wheel = (event) => {
      if (!event.ctrlKey && !event.metaKey) return
      event.preventDefault()
      setZoom((current) => Math.max(0.2, Math.min(4, round(current * (event.deltaY < 0 ? 1.1 : 1 / 1.1)))))
    }
    viewport.addEventListener('wheel', wheel, { passive: false })
    return () => viewport.removeEventListener('wheel', wheel)
  }, [])
  const zoomBy = (factor) => setZoom((current) => Math.max(0.2, Math.min(4, round(current * factor))))

  // Pointer position in page points. During a drag the page's screen position from the start of
  // the drag is used, so a scrollbar appearing mid-drag cannot make the element jump.
  const toPage = useCallback((event, frozen) => {
    const rect = frozen || svgRef.current.getBoundingClientRect()
    return { x: ((event.clientX - rect.left) / rect.width) * page.width, y: ((event.clientY - rect.top) / rect.height) * page.height }
  }, [page.width, page.height])
  const frameRect = () => {
    const rect = svgRef.current.getBoundingClientRect()
    return { left: rect.left, top: rect.top, width: rect.width, height: rect.height }
  }

  // ---------------------------------------------------------------- selection helpers

  const selectIds = useCallback((ids, additive = false) => {
    const expanded = withGroupMembers(docRef.current.elements, ids)
    setSelection((current) => {
      if (!additive) return expanded
      const allIn = expanded.every((id) => current.includes(id))
      return allIn ? current.filter((id) => !expanded.includes(id)) : [...new Set([...current, ...expanded])]
    })
  }, [])

  const add = useCallback((element) => {
    updateElements((items) => [...items, element])
    setSelection([element.id])
  }, [updateElements])

  const removeSelected = useCallback(() => {
    if (!selection.length) return
    const targets = docRef.current.elements.filter((element) => selection.includes(element.id) && !element.locked)
    if (!targets.length) { say('Locked elements cannot be deleted. Unlock them first.', 'error'); return }
    if (targets.some(mandatory)) say('The QR code and certificate ID are required — add them back before publishing.', 'error')
    const ids = targets.map((element) => element.id)
    updateElements((items) => items.filter((element) => !ids.includes(element.id)))
    setSelection([])
  }, [selection, updateElements, say])

  const copy = useCallback((cut = false) => {
    const items = docRef.current.elements.filter((element) => selection.includes(element.id))
    if (!items.length) return
    const payload = JSON.stringify(items)
    try { localStorage.setItem(CLIPBOARD_KEY, payload) } catch { /* storage full or blocked */ }
    clipboardMemory = payload
    if (cut) removeSelected()
  }, [selection, removeSelected])

  const paste = useCallback(() => {
    let payload = clipboardMemory
    try { payload = localStorage.getItem(CLIPBOARD_KEY) || payload } catch { /* blocked */ }
    if (!payload) return
    let items
    try { items = JSON.parse(payload) } catch { return }
    if (!Array.isArray(items) || !items.length) return
    const copies = duplicateElements(items, items.map((item) => item.id), newId, 14)
    updateElements((current) => [...current, ...copies])
    setSelection(copies.map((item) => item.id))
    try { localStorage.setItem(CLIPBOARD_KEY, JSON.stringify(copies)) } catch { /* blocked */ }
  }, [updateElements])

  const duplicate = useCallback(() => {
    const copies = duplicateElements(docRef.current.elements, selection, newId)
    if (!copies.length) return
    updateElements((items) => [...items, ...copies])
    setSelection(copies.map((item) => item.id))
  }, [selection, updateElements])

  const order = (modeName) => updateElements((items) => reorder(items, selection, modeName))
  const doAlign = (modeName) => updateElements((items) => align(items, selection, modeName, page))
  const doDistribute = (axis) => updateElements((items) => distribute(items, selection, axis))
  const doGroup = () => { if (selection.length > 1) updateElements((items) => group(items, selection, newId())) }
  const doUngroup = () => updateElements((items) => ungroup(items, selection))
  const toggle = (ids, key) => {
    const items = docRef.current.elements.filter((element) => ids.includes(element.id))
    const value = !items.every((element) => element[key])
    patch(ids, { [key]: value })
  }
  const nudge = (dx, dy) => patch(selection, (element) => (element.locked ? {} : { x: round(element.x + dx), y: round(element.y + dy) }))

  // ---------------------------------------------------------------- pointer interactions

  const onElementPointerDown = (event, element) => {
    if (event.button !== 0 || spaceDown) return
    event.stopPropagation()
    setMenu(null)
    const additive = event.shiftKey || event.ctrlKey || event.metaKey
    let ids = selection
    if (!selection.includes(element.id) || additive) {
      ids = withGroupMembers(docRef.current.elements, [element.id])
      if (additive) { selectIds([element.id], true); return }
      setSelection(ids)
    }
    // pressing on one element of a multi-selection drags them all; a click without moving narrows to it
    const own = withGroupMembers(docRef.current.elements, [element.id])
    startMove(event, ids, ids.length > own.length ? own : null)
  }

  const startMove = (event, ids, narrowTo = null) => {
    const rect = frameRect()
    const start = toPage(event, rect)
    const snapshot = docRef.current
    const moving = snapshot.elements.filter((element) => ids.includes(element.id) && !element.locked)
    if (!moving.length) return
    dragRef.current = { kind: 'move', rect, start, snapshot, ids: moving.map((element) => element.id), bounds: unionBounds(moving), moved: false, narrowTo }
    event.currentTarget.setPointerCapture?.(event.pointerId)
  }

  const startResize = (event, handle) => {
    event.stopPropagation()
    if (!single || single.locked) return
    const rect = frameRect()
    dragRef.current = { kind: 'resize', rect, handle, start: toPage(event, rect), snapshot: docRef.current, element: single, moved: false }
    event.currentTarget.setPointerCapture?.(event.pointerId)
  }

  const startRotate = (event) => {
    event.stopPropagation()
    if (!single || single.locked || single.type === 'qr') return
    dragRef.current = { kind: 'rotate', rect: frameRect(), snapshot: docRef.current, element: single, moved: false }
    event.currentTarget.setPointerCapture?.(event.pointerId)
  }

  const onBackgroundPointerDown = (event) => {
    setMenu(null)
    if (event.button === 1 || spaceDown) {
      const viewport = viewportRef.current
      dragRef.current = { kind: 'pan', clientX: event.clientX, clientY: event.clientY, left: viewport.scrollLeft, top: viewport.scrollTop }
      event.preventDefault()
      return
    }
    if (event.button !== 0) return
    if (editingText) commitText()
    const rect = frameRect()
    const start = toPage(event, rect)
    if (!(event.shiftKey || event.ctrlKey || event.metaKey)) setSelection([])
    dragRef.current = { kind: 'marquee', rect, start, base: event.shiftKey ? selection : [] }
    setMarquee({ x: start.x, y: start.y, w: 0, h: 0 })
  }

  const onPointerMove = (event) => {
    const drag = dragRef.current
    if (!drag) return
    if (drag.kind === 'pan') {
      const viewport = viewportRef.current
      viewport.scrollLeft = drag.left - (event.clientX - drag.clientX)
      viewport.scrollTop = drag.top - (event.clientY - drag.clientY)
      return
    }
    const point = toPage(event, drag.rect)
    if (drag.kind === 'marquee') {
      const box = { x: Math.min(drag.start.x, point.x), y: Math.min(drag.start.y, point.y), w: Math.abs(point.x - drag.start.x), h: Math.abs(point.y - drag.start.y) }
      setMarquee(box)
      const hits = docRef.current.elements.filter((element) => {
        if (element.hidden || element.locked) return false
        const b = rotatedBounds(element)
        return b.x < box.x + box.w && b.x + b.w > box.x && b.y < box.y + box.h && b.y + b.h > box.y
      }).map((element) => element.id)
      setSelection([...new Set([...drag.base, ...withGroupMembers(docRef.current.elements, hits)])])
      return
    }
    if (!drag.moved) { checkpoint(drag.snapshot); drag.moved = true }
    if (drag.kind === 'move') {
      let dx = point.x - drag.start.x
      let dy = point.y - drag.start.y
      if (event.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0 }
      const others = drag.snapshot.elements.filter((element) => !drag.ids.includes(element.id) && !element.hidden)
      const target = { ...drag.bounds, x: drag.bounds.x + dx, y: drag.bounds.y + dy }
      const snapped = snapBox(target, others, page, { grid: grid ? 10 : 0, guides: guidesOn && !event.altKey, threshold: 5 / zoom })
      dx = snapped.x - drag.bounds.x
      dy = snapped.y - drag.bounds.y
      setGuides(snapped.guides)
      const originals = new Map(drag.snapshot.elements.map((element) => [element.id, element]))
      setDoc((current) => ({ ...current, elements: current.elements.map((element) => {
        if (!drag.ids.includes(element.id)) return element
        const original = originals.get(element.id)
        return { ...element, x: round(original.x + dx), y: round(original.y + dy) }
      }) }), { record: false })
      setDirty(true)
    }
    if (drag.kind === 'resize') {
      const element = drag.element
      const [hx, hy] = drag.handle
      const angle = ((element.type === 'qr' ? 0 : element.rotation || 0) * Math.PI) / 180
      const cos = Math.cos(angle)
      const sin = Math.sin(angle)
      const c0 = { x: element.x + element.w / 2, y: element.y + element.h / 2 }
      const rel = { x: point.x - c0.x, y: point.y - c0.y }
      const local = { x: rel.x * cos + rel.y * sin, y: -rel.x * sin + rel.y * cos }
      const min = element.type === 'qr' ? 30 : 4
      let w = hx ? Math.max(min, hx * local.x + element.w / 2) : element.w
      let h = hy ? Math.max(element.type === 'shape' && element.shape === 'line' ? 1 : min, hy * local.y + element.h / 2) : element.h
      const keepRatio = (event.shiftKey || element.type === 'image' || element.type === 'qr') && hx && hy
      if (keepRatio) {
        const ratio = element.w / element.h
        if (w / h > ratio) h = w / ratio
        else w = h * ratio
      }
      // keep the opposite edge/corner where it was
      const anchor = { x: -hx * element.w / 2, y: -hy * element.h / 2 }
      const centre = { x: hx ? anchor.x + hx * w / 2 : 0, y: hy ? anchor.y + hy * h / 2 : 0 }
      const world = { x: c0.x + centre.x * cos - centre.y * sin, y: c0.y + centre.x * sin + centre.y * cos }
      setDoc((current) => ({ ...current, elements: current.elements.map((item) => (item.id === element.id ? {
        ...item, x: round(world.x - w / 2), y: round(world.y - h / 2), w: round(w), h: round(h),
      } : item)) }), { record: false })
      setDirty(true)
    }
    if (drag.kind === 'rotate') {
      const element = drag.element
      const c0 = { x: element.x + element.w / 2, y: element.y + element.h / 2 }
      let degrees = (Math.atan2(point.y - c0.y, point.x - c0.x) * 180) / Math.PI + 90
      if (degrees > 180) degrees -= 360
      degrees = event.shiftKey ? Math.round(degrees / 15) * 15 : Math.round(degrees)
      if (Math.abs(degrees) < 2) degrees = 0
      setDoc((current) => ({ ...current, elements: current.elements.map((item) => (item.id === element.id ? { ...item, rotation: degrees } : item)) }), { record: false })
      setDirty(true)
    }
  }

  const onPointerUp = () => {
    const drag = dragRef.current
    if (drag?.kind === 'move' && !drag.moved && drag.narrowTo) setSelection(drag.narrowTo)
    dragRef.current = null
    setMarquee(null)
    setGuides([])
  }

  const onContextMenu = (event, element) => {
    event.preventDefault()
    event.stopPropagation()
    if (element && !selection.includes(element.id)) selectIds([element.id])
    const viewport = viewportRef.current
    const rect = viewport.getBoundingClientRect()
    // keep the menu (about 230 × 430 px) inside the visible canvas area
    const x = Math.max(4, Math.min(event.clientX - rect.left, viewport.clientWidth - 234))
    const y = Math.max(4, Math.min(event.clientY - rect.top, viewport.clientHeight - 434))
    setMenu({ x: x + viewport.scrollLeft, y: y + viewport.scrollTop, onElement: Boolean(element) })
  }

  // ---------------------------------------------------------------- inline text editing

  const editingRef = useRef(null)
  editingRef.current = editingText
  const beginText = (element) => {
    if (element.type !== 'text' || element.locked) return
    setSelection([element.id])
    setEditingText({ id: element.id, value: element.text })
  }
  const commitText = useCallback(() => {
    const current = editingRef.current
    if (!current) return
    editingRef.current = null
    setEditingText(null)
    const element = docRef.current.elements.find((item) => item.id === current.id)
    if (element && element.text !== current.value) patch([current.id], { text: current.value })
  }, [patch])

  // ---------------------------------------------------------------- keyboard

  useEffect(() => {
    const typing = (target) => target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable)
    const down = (event) => {
      if (event.code === 'Space' && !typing(event.target)) { setSpaceDown(true); if (!typing(event.target)) event.preventDefault() }
      if (typing(event.target)) {
        if (event.key === 'Escape' && editingText) { editingRef.current = null; setEditingText(null); event.preventDefault() }
        if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && editingText) { commitText(); event.preventDefault() }
        return
      }
      const mod = event.ctrlKey || event.metaKey
      const key = event.key.toLowerCase()
      if (mod && key === 'z' && !event.shiftKey) { undo(); event.preventDefault() }
      else if (mod && (key === 'y' || (key === 'z' && event.shiftKey))) { redo(); event.preventDefault() }
      else if (mod && key === 'c') { copy(); event.preventDefault() }
      else if (mod && key === 'x') { copy(true); event.preventDefault() }
      else if (mod && key === 'v') { paste(); event.preventDefault() }
      else if (mod && key === 'd') { duplicate(); event.preventDefault() }
      else if (mod && key === 'a') { setSelection(docRef.current.elements.filter((element) => !element.locked && !element.hidden).map((element) => element.id)); event.preventDefault() }
      else if (mod && key === 'g' && event.shiftKey) { doUngroup(); event.preventDefault() }
      else if (mod && key === 'g') { doGroup(); event.preventDefault() }
      else if (mod && key === 's') { save(); event.preventDefault() }
      else if (mod && key === '0') { fit(); event.preventDefault() }
      else if (mod && (key === '=' || key === '+')) { zoomBy(1.2); event.preventDefault() }
      else if (mod && key === '-') { zoomBy(1 / 1.2); event.preventDefault() }
      else if (mod && event.key === ']') { order(event.shiftKey ? 'front' : 'forward'); event.preventDefault() }
      else if (mod && event.key === '[') { order(event.shiftKey ? 'back' : 'backward'); event.preventDefault() }
      else if (key === 'delete' || key === 'backspace') { removeSelected(); event.preventDefault() }
      else if (key === 'escape') { setSelection([]); setMenu(null) }
      else if (key === 'enter' && single?.type === 'text') { beginText(single); event.preventDefault() }
      else if (key.startsWith('arrow') && selection.length) {
        const step = event.shiftKey ? 10 : 1
        nudge(key === 'arrowleft' ? -step : key === 'arrowright' ? step : 0, key === 'arrowup' ? -step : key === 'arrowdown' ? step : 0)
        event.preventDefault()
      }
    }
    const up = (event) => { if (event.code === 'Space') setSpaceDown(false) }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    return () => { window.removeEventListener('keydown', down); window.removeEventListener('keyup', up) }
  })

  // ---------------------------------------------------------------- server actions

  const uploadImage = async (file, replaceId) => {
    if (!file) return
    const body = new FormData()
    body.append('file', file)
    setBusy('upload')
    try {
      const asset = await portalApi('/api/certificate-canvas/assets/', { method: 'POST', body })
      setNaturals((current) => ({ ...current, [asset.src]: asset.natural }))
      setUploads((current) => [asset, ...current.filter((item) => item.src !== asset.src)])
      if (replaceId) patch([replaceId], { src: asset.src, natural: asset.natural, crop: null })
      else add(make.image(asset))
      say(replaceId ? 'Image replaced.' : 'Image added.')
    } catch (uploadError) {
      say(uploadError.message, 'error')
    } finally {
      setBusy('')
    }
  }

  const payload = () => ({ name: name.trim() || 'Untitled certificate', categories, design: docRef.current })

  async function save({ quiet = false } = {}) {
    setBusy('save')
    try {
      const body = JSON.stringify(payload())
      const result = saved?.id
        ? await portalApi(`/api/certificate-templates/${saved.id}/`, { method: 'PATCH', body })
        : await portalApi('/api/certificate-templates/', { method: 'POST', body })
      setSaved(result)
      setDirty(false)
      if (!quiet) say(`“${result.name}” saved as ${result.status === 'published' ? 'the published version' : 'a draft'} (v${result.version}).`)
      onSaved?.(result)
      return result
    } catch (saveError) {
      if (saveError.status === 409) say(`${saveError.message}`, 'error')
      else say(saveError.message, 'error')
      return null
    } finally {
      setBusy('')
    }
  }

  const publish = async () => {
    if (problems.length) { say('Fix the items in the publishing checklist first.', 'error'); return }
    const result = dirty || !saved ? await save({ quiet: true }) : saved
    if (!result) return
    if (result.status === 'published') { say(`“${result.name}” is published (v${result.version}).`); return }
    setBusy('publish')
    try {
      const published = await portalApi(`/api/certificate-templates/${result.id}/publish/`, { method: 'POST', body: JSON.stringify({}) })
      setSaved(published)
      say(`“${published.name}” is published and available on every certificate screen.`)
      onSaved?.(published)
    } catch (publishError) {
      say(publishError.message, 'error')
    } finally {
      setBusy('')
    }
  }

  const serverPdf = async () => {
    setBusy('pdf')
    try {
      const blob = await portalBlob('/api/certificate-templates/preview/?as=pdf', {
        method: 'POST', body: JSON.stringify({ design: docRef.current, sample: mode === 'long' ? { sample: 'long' } : {} }),
      })
      const url = URL.createObjectURL(blob)
      window.open(url, '_blank', 'noopener')
      setTimeout(() => URL.revokeObjectURL(url), 60000)
    } catch (pdfError) {
      say(pdfError.message, 'error')
    } finally {
      setBusy('')
    }
  }

  const close = () => {
    if (dirty && !window.confirm('Leave the editor? Unsaved changes will be lost.')) return
    onClose(Boolean(saved))
  }

  // ---------------------------------------------------------------- render

  const width = page.width * zoom
  const height = page.height * zoom
  const handleSize = 9 / zoom
  const selectionBox = selected.length > 1 ? unionBounds(selected) : null
  const editingElement = editingText ? byId.get(editingText.id) : null

  return (
    <section className="cv-editor" aria-label="Certificate design editor">
      <header className="cv-topbar">
        <button type="button" className="cv-icon-button" onClick={close} title="Back to templates" aria-label="Back to templates"><ArrowLeft size={18} /></button>
        <input className="cv-name" value={name} onChange={(event) => { setName(event.target.value); setDirty(true) }} aria-label="Template name" maxLength={120} />
        <span className={`cv-save-state${dirty ? ' is-dirty' : ''}`}>{dirty ? 'Unsaved changes' : saved ? `Saved · v${saved.version} · ${saved.status}` : ''}</span>
        <div className="cv-topbar-group">
          <button type="button" className="cv-icon-button" onClick={undo} disabled={!history.canUndo} title="Undo (Ctrl+Z)" aria-label="Undo"><Undo2 size={17} /></button>
          <button type="button" className="cv-icon-button" onClick={redo} disabled={!history.canRedo} title="Redo (Ctrl+Shift+Z)" aria-label="Redo"><Redo2 size={17} /></button>
        </div>
        <div className="cv-topbar-group">
          <button type="button" className="cv-icon-button" onClick={() => zoomBy(1 / 1.2)} title="Zoom out (Ctrl+−)" aria-label="Zoom out"><Minus size={16} /></button>
          <button type="button" className="cv-zoom" onClick={() => setZoom(1)} title="Actual size">{Math.round(zoom * 100)}%</button>
          <button type="button" className="cv-icon-button" onClick={() => zoomBy(1.2)} title="Zoom in (Ctrl+=)" aria-label="Zoom in"><Plus size={16} /></button>
          <button type="button" className="cv-icon-button" onClick={fit} title="Fit to screen (Ctrl+0)" aria-label="Fit to screen"><Maximize size={16} /></button>
        </div>
        <div className="cv-topbar-group">
          <button type="button" className={`cv-icon-button${grid ? ' is-on' : ''}`} onClick={() => setGrid(!grid)} title="Snap to a 10 pt grid" aria-pressed={grid} aria-label="Snap to grid"><Grid3x3 size={16} /></button>
          <button type="button" className={`cv-icon-button${guidesOn ? ' is-on' : ''}`} onClick={() => setGuidesOn(!guidesOn)} title="Smart guides (hold Alt to move freely)" aria-pressed={guidesOn} aria-label="Smart guides"><Magnet size={16} /></button>
        </div>
        <label className="cv-mode">
          <span>Preview with</span>
          <select value={mode} onChange={(event) => setMode(event.target.value)}>
            <option value="standard">Sample details</option>
            <option value="long">Long names &amp; titles</option>
            <option value="fields">Field names</option>
          </select>
        </label>
        <div className="cv-topbar-actions">
          <button type="button" className="portal-secondary-button" onClick={serverPdf} disabled={Boolean(busy)}><Download size={15} /> {busy === 'pdf' ? 'Rendering…' : 'PDF preview'}</button>
          <button type="button" className="portal-secondary-button" onClick={() => save()} disabled={Boolean(busy)}><Save size={15} /> {busy === 'save' ? 'Saving…' : 'Save draft'}</button>
          <button type="button" className="portal-primary-button" onClick={publish} disabled={Boolean(busy) || problems.length > 0} title={problems.length ? problems.join('\n') : 'Publish'}>
            <Send size={15} /> {busy === 'publish' ? 'Publishing…' : saved?.status === 'published' ? 'Update' : 'Publish'}
          </button>
        </div>
      </header>

      <div className="cv-body">
        <aside className="cv-left" aria-label="Elements and layers">
          <div className="cv-panel-tabs" role="tablist">
            <button type="button" role="tab" aria-selected={leftTab === 'elements'} className={leftTab === 'elements' ? 'active' : ''} onClick={() => setLeftTab('elements')}><Shapes size={15} /> Elements</button>
            <button type="button" role="tab" aria-selected={leftTab === 'layers'} className={leftTab === 'layers' ? 'active' : ''} onClick={() => setLeftTab('layers')}><Layers size={15} /> Layers <small>{elements.length}</small></button>
          </div>
          {leftTab === 'elements' ? (
            <ElementsPanel make={make} add={add} options={options} uploads={uploads} uploadImage={uploadImage} busy={busy} hasQr={elements.some((element) => element.type === 'qr')} />
          ) : (
            <LayersPanel elements={elements} selection={selection} selectIds={selectIds} toggle={toggle} patch={patch} updateElements={updateElements} beginText={beginText} />
          )}
        </aside>

        <div
          ref={viewportRef}
          className={`cv-viewport${spaceDown ? ' is-panning' : ''}`}
          onPointerDown={onBackgroundPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          onContextMenu={(event) => onContextMenu(event, null)}
        >
          <div className="cv-stage" style={{ width: width + 64, height: height + 64 }}>
            <div className="cv-page" style={{ width, height }}>
              <svg ref={svgRef} width={width} height={height} viewBox={`0 0 ${page.width} ${page.height}`} className="cv-svg" role="img" aria-label="Certificate canvas">
                <rect width={page.width} height={page.height} fill={page.background} />
                {elements.map((element) => (element.hidden && !selection.includes(element.id) ? null : (
                  <CanvasElement key={element.id} element={element} ctx={ctx} hidden={element.hidden} />
                )))}
                {grid && <GridLines page={page} />}
                {/* hit areas (transparent), above the artwork so every element can be picked */}
                {elements.map((element) => {
                  if (element.hidden) return null
                  const rotation = element.type === 'qr' ? 0 : element.rotation || 0
                  // unfilled frames are picked on their outline, so the page inside stays clickable
                  const outline = element.type === 'shape' && !element.fill && (element.shape === 'rect' || element.shape === 'ellipse')
                  return (
                    <rect key={element.id} data-hit={element.id} strokeWidth={outline ? Math.max(8 / zoom, element.strokeWidth * (element.double ? 4 : 1)) : undefined} data-label={elementLabel(element)} x={element.x} y={element.y} width={element.w} height={Math.max(element.h, 4 / zoom)}
                      transform={rotation ? `rotate(${rotation} ${element.x + element.w / 2} ${element.y + element.h / 2})` : undefined}
                      className={`cv-hit${element.locked ? ' is-locked' : ''}${outline ? ' is-outline' : ''}`}
                      onPointerDown={(event) => onElementPointerDown(event, element)}
                      onDoubleClick={() => (element.type === 'text' ? beginText(element) : element.type === 'image' && !element.locked ? document.getElementById('cv-replace-image')?.click() : null)}
                      onContextMenu={(event) => onContextMenu(event, element)} />
                  )
                })}
                {selected.map((element) => <SelectionOutline key={element.id} element={element} zoom={zoom} />)}
                {selectionBox && <rect x={selectionBox.x} y={selectionBox.y} width={selectionBox.w} height={selectionBox.h} className="cv-multi-box" strokeWidth={1 / zoom} />}
                {single && !single.locked && !editingText && (
                  <Handles element={single} size={handleSize} zoom={zoom} onResize={startResize} onRotate={startRotate} />
                )}
                {guides.map((guide, index) => (guide.axis === 'x'
                  ? <line key={index} x1={guide.at} x2={guide.at} y1={0} y2={page.height} className="cv-guide" strokeWidth={1 / zoom} />
                  : <line key={index} y1={guide.at} y2={guide.at} x1={0} x2={page.width} className="cv-guide" strokeWidth={1 / zoom} />))}
                {marquee && <rect x={marquee.x} y={marquee.y} width={marquee.w} height={marquee.h} className="cv-marquee" strokeWidth={1 / zoom} />}
              </svg>
              {editingElement && (
                <textarea
                  className="cv-inline-text"
                  autoFocus
                  value={editingText.value}
                  onChange={(event) => setEditingText({ ...editingText, value: event.target.value })}
                  onBlur={commitText}
                  onPointerDown={(event) => event.stopPropagation()}
                  style={{
                    left: editingElement.x * zoom, top: editingElement.y * zoom, width: Math.max(editingElement.w, 120) * zoom, minHeight: Math.max(editingElement.h, 30) * zoom,
                    transform: editingElement.rotation ? `rotate(${editingElement.rotation}deg)` : undefined,
                    fontSize: Math.max(12, Math.min(28, editingElement.size * zoom * 0.7)), textAlign: editingElement.align,
                  }}
                  aria-label="Edit text (Ctrl+Enter to finish, Esc to cancel)"
                />
              )}
            </div>
          </div>
          {menu && (
            <ContextMenu
              at={menu}
              hasSelection={selection.length > 0}
              close={() => setMenu(null)}
              actions={{
                cut: () => copy(true), copy: () => copy(), paste, duplicate, remove: removeSelected,
                front: () => order('front'), forward: () => order('forward'), backward: () => order('backward'), back: () => order('back'),
                group: doGroup, ungroup: doUngroup, lock: () => toggle(selection, 'locked'), hide: () => toggle(selection, 'hidden'),
                edit: single?.type === 'text' ? () => beginText(single) : null,
              }}
              canGroup={selection.length > 1}
              canUngroup={selected.some((element) => element.group)}
            />
          )}
          <input id="cv-replace-image" type="file" accept="image/png,image/jpeg" hidden onChange={(event) => { uploadImage(event.target.files?.[0], single?.id); event.target.value = '' }} />
        </div>

        <aside className="cv-right" aria-label="Properties">
          <Checklist problems={problems} siteConfigured={options.site_url_configured} siteUrl={options.public_site_url} />
          {selected.length === 0 && <PageProperties doc={doc} update={update} categories={categories} setCategories={(value) => { setCategories(value); setDirty(true) }} />}
          {selected.length > 1 && (
            <MultiProperties count={selected.length} doAlign={doAlign} doDistribute={doDistribute} doGroup={doGroup} doUngroup={doUngroup}
              canUngroup={selected.some((element) => element.group)} selected={selected} patch={patch} selection={selection} />
          )}
          {single && (
            <ElementProperties key={single.id} element={single} patch={(changes, opts) => patch([single.id], changes, opts)} options={options}
              doAlign={doAlign} order={order} remove={removeSelected} duplicate={duplicate} toggle={(key) => toggle([single.id], key)}
              replaceImage={() => document.getElementById('cv-replace-image')?.click()} uploads={uploads} naturals={naturals} />
          )}
        </aside>
      </div>
    </section>
  )
}

// ---------------------------------------------------------------- canvas overlays

function GridLines({ page }) {
  const lines = []
  for (let x = 10; x < page.width; x += 10) lines.push(<line key={`x${x}`} x1={x} x2={x} y1={0} y2={page.height} className={x % 50 === 0 ? 'cv-grid-major' : 'cv-grid'} />)
  for (let y = 10; y < page.height; y += 10) lines.push(<line key={`y${y}`} y1={y} y2={y} x1={0} x2={page.width} className={y % 50 === 0 ? 'cv-grid-major' : 'cv-grid'} />)
  return <g pointerEvents="none">{lines}</g>
}

function SelectionOutline({ element, zoom }) {
  const rotation = element.type === 'qr' ? 0 : element.rotation || 0
  return (
    <rect x={element.x} y={element.y} width={element.w} height={element.h} strokeWidth={1.4 / zoom}
      className={`cv-outline${element.locked ? ' is-locked' : ''}`}
      transform={rotation ? `rotate(${rotation} ${element.x + element.w / 2} ${element.y + element.h / 2})` : undefined} />
  )
}

const HANDLES = [[-1, -1], [0, -1], [1, -1], [1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0]]
const CURSORS = { '-1,-1': 'nwse-resize', '1,1': 'nwse-resize', '1,-1': 'nesw-resize', '-1,1': 'nesw-resize', '0,-1': 'ns-resize', '0,1': 'ns-resize', '-1,0': 'ew-resize', '1,0': 'ew-resize' }

function Handles({ element, size, zoom, onResize, onRotate }) {
  const rotation = element.type === 'qr' ? 0 : element.rotation || 0
  const cx = element.x + element.w / 2
  const cy = element.y + element.h / 2
  const handles = element.type === 'qr' ? HANDLES.filter(([hx, hy]) => hx && hy) : HANDLES
  return (
    <g transform={rotation ? `rotate(${rotation} ${cx} ${cy})` : undefined}>
      {element.type !== 'qr' && (
        <>
          <line x1={cx} x2={cx} y1={element.y} y2={element.y - 22 / zoom} className="cv-rotate-stem" strokeWidth={1 / zoom} />
          <circle cx={cx} cy={element.y - 22 / zoom} r={size * 0.62} className="cv-rotate-handle" strokeWidth={1.2 / zoom} onPointerDown={onRotate} aria-label="Rotate" />
        </>
      )}
      {handles.map(([hx, hy]) => (
        <rect key={`${hx},${hy}`} x={cx + (hx * element.w) / 2 - size / 2} y={cy + (hy * element.h) / 2 - size / 2} width={size} height={size} rx={1.5 / zoom}
          className="cv-handle" strokeWidth={1.2 / zoom} style={{ cursor: CURSORS[`${hx},${hy}`] }} onPointerDown={(event) => onResize(event, [hx, hy])} />
      ))}
    </g>
  )
}

function ContextMenu({ at, actions, hasSelection, close, canGroup, canUngroup }) {
  const item = (label, action, shortcut, Icon, disabled = false) => (
    <button type="button" role="menuitem" disabled={disabled || !action} onPointerDown={(event) => event.stopPropagation()} onClick={() => { action?.(); close() }}>
      {Icon && <Icon size={14} />}<span>{label}</span>{shortcut && <kbd>{shortcut}</kbd>}
    </button>
  )
  return (
    <div className="cv-menu" role="menu" style={{ left: at.x, top: at.y }} onPointerDown={(event) => event.stopPropagation()} onContextMenu={(event) => event.preventDefault()}>
      {actions.edit && item('Edit text', actions.edit, 'Enter', PenLine)}
      {item('Cut', actions.cut, 'Ctrl+X', Scissors, !hasSelection)}
      {item('Copy', actions.copy, 'Ctrl+C', Copy, !hasSelection)}
      {item('Paste', actions.paste, 'Ctrl+V', ClipboardPaste)}
      {item('Duplicate', actions.duplicate, 'Ctrl+D', Copy, !hasSelection)}
      <hr />
      {item('Bring to front', actions.front, 'Ctrl+Shift+]', ArrowUpToLine, !hasSelection)}
      {item('Bring forward', actions.forward, 'Ctrl+]', ChevronUp, !hasSelection)}
      {item('Send backward', actions.backward, 'Ctrl+[', ChevronDown, !hasSelection)}
      {item('Send to back', actions.back, 'Ctrl+Shift+[', ArrowDownToLine, !hasSelection)}
      <hr />
      {item('Group', actions.group, 'Ctrl+G', Group, !canGroup)}
      {item('Ungroup', actions.ungroup, 'Ctrl+Shift+G', Ungroup, !canUngroup)}
      {item('Lock / unlock', actions.lock, null, Lock, !hasSelection)}
      {item('Hide / show', actions.hide, null, EyeOff, !hasSelection)}
      <hr />
      {item('Delete', actions.remove, 'Del', Trash2, !hasSelection)}
    </div>
  )
}

// ---------------------------------------------------------------- left panel

function ElementsPanel({ make, add, options, uploads, uploadImage, busy, hasQr }) {
  const fields = ['recipient_name', 'title', 'event_name', 'description', 'achievement', 'dates', 'issue_date', 'team_id', 'college', 'place', 'department', 'organization']
  return (
    <div className="cv-elements">
      <h4>Text</h4>
      <div className="cv-tile-row">
        <button type="button" className="cv-tile" onClick={() => add(make.heading())}><Type size={18} /><span>Heading</span></button>
        <button type="button" className="cv-tile" onClick={() => add(make.body())}><Type size={14} /><span>Body text</span></button>
      </div>
      <h4>Dynamic fields</h4>
      <p className="cv-hint">Filled in for each certificate. Long values shrink to fit their box.</p>
      <div className="cv-chip-list">
        {fields.map((key) => (
          <button key={key} type="button" className="cv-chip" onClick={() => add(make.field(key))} title={`{{${key}}}`}>{options.placeholders[key] || key}</button>
        ))}
      </div>
      <h4>Verification <span className="cv-required">required</span></h4>
      <div className="cv-tile-row">
        <button type="button" className="cv-tile" onClick={() => add(make.qr())} disabled={hasQr} title={hasQr ? 'This design already has its QR code' : 'Add the verification QR code'}><QrCode size={18} /><span>QR code</span></button>
        <button type="button" className="cv-tile" onClick={() => add(make.idLine())}><Type size={14} /><span>Certificate ID</span></button>
      </div>
      <h4>Signatures</h4>
      <div className="cv-tile-row">
        <button type="button" className="cv-tile" onClick={() => add(make.signatures())}><PenLine size={18} /><span>Signatory row</span></button>
      </div>
      <p className="cv-hint">Uses the signatories configured for each program (names, designations and signature images).</p>
      <h4>Shapes</h4>
      <div className="cv-tile-grid">
        <button type="button" className="cv-tile" onClick={() => add(make.shape('rect'))} title="Rectangle / frame"><Square size={18} /><span>Frame</span></button>
        <button type="button" className="cv-tile" onClick={() => add(make.shape('ellipse'))} title="Ellipse"><Circle size={18} /><span>Ellipse</span></button>
        <button type="button" className="cv-tile" onClick={() => add(make.shape('line'))} title="Line"><Slash size={18} /><span>Line</span></button>
        <button type="button" className="cv-tile" onClick={() => add(make.shape('polygon'))} title="Diamond"><Hexagon size={18} /><span>Diamond</span></button>
        <button type="button" className="cv-tile" onClick={() => add(make.shape('star'))} title="Seal / star"><Star size={18} /><span>Seal</span></button>
        <button type="button" className="cv-tile" onClick={() => add(make.shape('laurel'))} title="Laurel sprig"><Sprout size={18} /><span>Laurel</span></button>
      </div>
      <h4>Logos &amp; images</h4>
      <div className="cv-asset-grid">
        {[...options.assets, ...uploads].map((asset) => (
          <button key={asset.src} type="button" className="cv-asset" onClick={() => add(make.image(asset))} title={asset.label || asset.name || 'Image'}>
            <img src={asset.url} alt="" /><span>{asset.label || asset.name || 'Uploaded image'}</span>
          </button>
        ))}
      </div>
      <label className="cv-upload">
        <input type="file" accept="image/png,image/jpeg" disabled={busy === 'upload'} onChange={(event) => { uploadImage(event.target.files?.[0]); event.target.value = '' }} />
        <ImagePlus size={16} /> {busy === 'upload' ? 'Uploading…' : 'Upload image (PNG or JPEG, ≤ 5 MB)'}
      </label>
    </div>
  )
}

function LayersPanel({ elements, selection, selectIds, toggle, patch, updateElements, beginText }) {
  const [renaming, setRenaming] = useState(null)
  const [dragId, setDragId] = useState(null)
  const rows = [...elements].reverse()
  const drop = (targetId) => {
    if (!dragId || dragId === targetId) return
    updateElements((items) => {
      const moving = items.find((item) => item.id === dragId)
      const rest = items.filter((item) => item.id !== dragId)
      const index = rest.findIndex((item) => item.id === targetId)
      rest.splice(index + 1, 0, moving) // dropped above the target in the (front-first) list
      return rest
    })
    setDragId(null)
  }
  return (
    <ol className="cv-layers" aria-label="Layers, front to back">
      {rows.map((element) => (
        <li key={element.id}
          className={`${selection.includes(element.id) ? 'is-selected' : ''}${element.hidden ? ' is-hidden' : ''}${dragId === element.id ? ' is-dragging' : ''}`}
          draggable={renaming !== element.id}
          onDragStart={() => setDragId(element.id)}
          onDragOver={(event) => event.preventDefault()}
          onDrop={() => drop(element.id)}
          onDragEnd={() => setDragId(null)}
          onClick={(event) => selectIds([element.id], event.shiftKey || event.ctrlKey || event.metaKey)}
          onDoubleClick={() => setRenaming(element.id)}>
          <span className={`cv-layer-type is-${element.type}`} aria-hidden="true">{element.type === 'text' ? 'T' : element.type === 'qr' ? 'QR' : element.type === 'image' ? 'IMG' : element.type === 'signatures' ? 'SIG' : '◆'}</span>
          {renaming === element.id ? (
            <input autoFocus defaultValue={element.name || ''} placeholder={elementLabel(element)} onClick={(event) => event.stopPropagation()}
              onBlur={(event) => { patch([element.id], { name: event.target.value.trim().slice(0, 80) }); setRenaming(null) }}
              onKeyDown={(event) => { if (event.key === 'Enter') event.currentTarget.blur(); if (event.key === 'Escape') setRenaming(null) }} />
          ) : (
            <span className="cv-layer-name" title={elementLabel(element)}>{elementLabel(element)}{element.group && <small> · group</small>}{mandatory(element) && <small className="cv-required"> required</small>}</span>
          )}
          {element.type === 'text' && <button type="button" className="cv-layer-button" onClick={(event) => { event.stopPropagation(); beginText(element) }} title="Edit text" aria-label="Edit text"><PenLine size={13} /></button>}
          <button type="button" className="cv-layer-button" onClick={(event) => { event.stopPropagation(); toggle([element.id], 'hidden') }} title={element.hidden ? 'Show' : 'Hide'} aria-label={element.hidden ? 'Show' : 'Hide'}>{element.hidden ? <EyeOff size={13} /> : <Eye size={13} />}</button>
          <button type="button" className="cv-layer-button" onClick={(event) => { event.stopPropagation(); toggle([element.id], 'locked') }} title={element.locked ? 'Unlock' : 'Lock'} aria-label={element.locked ? 'Unlock' : 'Lock'}>{element.locked ? <Lock size={13} /> : <LockOpen size={13} />}</button>
        </li>
      ))}
    </ol>
  )
}

// ---------------------------------------------------------------- right panel

function Checklist({ problems, siteConfigured, siteUrl }) {
  return (
    <section className={`cv-checklist${problems.length ? ' has-problems' : ''}`} aria-live="polite">
      {problems.length ? (
        <>
          <strong><AlertTriangle size={15} /> Before publishing</strong>
          <ul>{problems.map((problem) => <li key={problem}>{problem}</li>)}</ul>
        </>
      ) : <strong><CheckCircle2 size={15} /> Ready to publish: QR code, certificate ID and name are in place.</strong>}
      {!siteConfigured && (
        <p className="cv-note">QR codes currently point to <code>{siteUrl || 'this portal'}</code>. Set <code>SITE_URL</code> on the server to the public address so phones can open them.</p>
      )}
    </section>
  )
}

function Field({ label, children, wide }) {
  return <label className={`cv-field${wide ? ' is-wide' : ''}`}><span>{label}</span>{children}</label>
}

function NumberInput({ value, onChange, step = 1, min, max }) {
  const [draft, setDraft] = useState(String(round(value)))
  useEffect(() => { setDraft(String(round(value))) }, [value])
  const commit = (raw) => {
    const number = Number(raw)
    if (raw === '' || Number.isNaN(number)) { setDraft(String(round(value))); return }
    const clamped = Math.min(max ?? Infinity, Math.max(min ?? -Infinity, number))
    if (clamped !== value) onChange(clamped)
    setDraft(String(round(clamped)))
  }
  return <input type="number" value={draft} step={step} min={min} max={max} onChange={(event) => setDraft(event.target.value)} onBlur={(event) => commit(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') commit(event.currentTarget.value) }} />
}

function ColorInput({ value, onChange, allowNone }) {
  return (
    <span className="cv-color">
      <input type="color" value={value || '#ffffff'} onChange={(event) => onChange(event.target.value.toUpperCase())} />
      <input type="text" value={value || ''} placeholder={allowNone ? 'none' : ''} maxLength={7} onChange={(event) => {
        const text = event.target.value.trim()
        if (/^#[0-9a-fA-F]{6}$/.test(text)) onChange(text.toUpperCase())
        else if (allowNone && text === '') onChange('')
      }} />
      {allowNone && value && <button type="button" className="cv-none" onClick={() => onChange('')} title="No colour">∅</button>}
    </span>
  )
}

const SWATCHES = ['#102A52', '#071B3A', '#C99A35', '#EAC66D', '#FFFFFF', '#FBF7EE', '#F3EBD8', '#3B4A63', '#5C6A80', '#0B0B0B']

function Swatches({ onPick }) {
  return <div className="cv-swatches">{SWATCHES.map((color) => <button key={color} type="button" style={{ background: color }} onClick={() => onPick(color)} title={color} aria-label={`Use ${color}`} />)}</div>
}

function PageProperties({ doc, update, categories, setCategories }) {
  const page = doc.page
  const setPage = (changes) => update((current) => {
    const next = { ...current.page, ...changes }
    if (changes.orientation && changes.orientation !== current.page.orientation) {
      ;[next.width, next.height] = [current.page.height, current.page.width]
    }
    if (changes.size) {
      const sizes = { A4: [595.28, 841.89], Letter: [612, 792] }[changes.size]
      ;[next.width, next.height] = next.orientation === 'portrait' ? sizes : [sizes[1], sizes[0]]
    }
    return { ...current, page: next }
  })
  const extraction = doc.meta?.extraction
  return (
    <section className="cv-props">
      <h4>Page</h4>
      <div className="cv-field-grid">
        <Field label="Size"><select value={page.size} onChange={(event) => setPage({ size: event.target.value })}><option>A4</option><option>Letter</option></select></Field>
        <Field label="Orientation"><select value={page.orientation} onChange={(event) => setPage({ orientation: event.target.value })}><option value="landscape">Landscape</option><option value="portrait">Portrait</option></select></Field>
        <Field label="Background" wide><ColorInput value={page.background} onChange={(value) => setPage({ background: value })} /></Field>
      </div>
      <Swatches onPick={(value) => setPage({ background: value })} />
      <p className="cv-hint">Changing size or orientation keeps element positions; use Fit and the align tools to rearrange.</p>
      <h4>Used for</h4>
      <div className="cv-checks">
        {Object.entries(CATEGORY_LABELS).map(([key, label]) => (
          <label key={key}><input type="checkbox" checked={categories.includes(key)} onChange={(event) => {
            const next = event.target.checked ? [...categories, key] : categories.filter((item) => item !== key)
            if (next.length) setCategories(next)
          }} /> {label}</label>
        ))}
      </div>
      {extraction && (
        <>
          <h4>From the reference upload</h4>
          <ul className="cv-extraction">
            {Object.entries(extraction).filter(([key]) => key !== 'notes').map(([key, value]) => <li key={key}><span>{key.replace(/_/g, ' ')}</span><strong>{String(value)}</strong></li>)}
          </ul>
          {Array.isArray(doc.meta.extraction.notes) && doc.meta.extraction.notes.map((note) => <p key={note} className="cv-hint">{note}</p>)}
        </>
      )}
      <h4>Shortcuts</h4>
      <dl className="cv-shortcuts">
        <div><dt>Ctrl+Z / Ctrl+Shift+Z</dt><dd>Undo / redo</dd></div>
        <div><dt>Ctrl+C, X, V, D</dt><dd>Copy, cut, paste, duplicate</dd></div>
        <div><dt>Arrows (Shift ×10)</dt><dd>Nudge 1 pt</dd></div>
        <div><dt>Shift-click / drag box</dt><dd>Multi-select</dd></div>
        <div><dt>Ctrl+G / Ctrl+Shift+G</dt><dd>Group / ungroup</dd></div>
        <div><dt>Ctrl+] / Ctrl+[</dt><dd>Forward / backward</dd></div>
        <div><dt>Double-click / Enter</dt><dd>Edit text, replace image</dd></div>
        <div><dt>Space-drag, Ctrl+wheel</dt><dd>Pan, zoom</dd></div>
        <div><dt>Shift while resizing / rotating</dt><dd>Keep ratio / 15° steps</dd></div>
        <div><dt>Alt while dragging</dt><dd>Ignore guides</dd></div>
      </dl>
    </section>
  )
}

function AlignBar({ doAlign, doDistribute }) {
  return (
    <div className="cv-align-bar">
      <button type="button" onClick={() => doAlign('left')} title="Align left"><AlignStartVertical size={15} /></button>
      <button type="button" onClick={() => doAlign('center')} title="Align centre"><AlignCenterVertical size={15} /></button>
      <button type="button" onClick={() => doAlign('right')} title="Align right"><AlignEndVertical size={15} /></button>
      <button type="button" onClick={() => doAlign('top')} title="Align top"><AlignStartHorizontal size={15} /></button>
      <button type="button" onClick={() => doAlign('middle')} title="Align middle"><AlignCenterHorizontal size={15} /></button>
      <button type="button" onClick={() => doAlign('bottom')} title="Align bottom"><AlignEndHorizontal size={15} /></button>
      {doDistribute && <button type="button" onClick={() => doDistribute('horizontal')} title="Distribute horizontally"><StretchHorizontal size={15} /></button>}
      {doDistribute && <button type="button" onClick={() => doDistribute('vertical')} title="Distribute vertically"><StretchVertical size={15} /></button>}
    </div>
  )
}

function MultiProperties({ count, doAlign, doDistribute, doGroup, doUngroup, canUngroup, selected, patch, selection }) {
  const opacity = selected.every((element) => element.opacity === selected[0].opacity) ? selected[0].opacity : 1
  return (
    <section className="cv-props">
      <h4>{count} elements selected</h4>
      <p className="cv-hint">Aligning uses the selection&apos;s bounds; distributing needs three or more.</p>
      <AlignBar doAlign={doAlign} doDistribute={doDistribute} />
      <div className="cv-button-row">
        <button type="button" className="portal-small-button" onClick={doGroup}><Group size={14} /> Group</button>
        <button type="button" className="portal-small-button" onClick={doUngroup} disabled={!canUngroup}><Ungroup size={14} /> Ungroup</button>
      </div>
      <Field label={`Opacity ${Math.round(opacity * 100)}%`} wide>
        <input type="range" min={0} max={1} step={0.05} value={opacity} onChange={(event) => patch(selection, (element) => (element.type === 'qr' ? {} : { opacity: Number(event.target.value) }))} />
      </Field>
    </section>
  )
}

function ElementProperties({ element, patch, options, doAlign, order, remove, duplicate, toggle, replaceImage, uploads, naturals }) {
  const fontOptions = Object.entries(options.fonts).map(([key, info]) => <option key={key} value={key}>{info.label}</option>)
  const set = (key) => (value) => patch({ [key]: value })
  return (
    <section className="cv-props">
      <div className="cv-props-head">
        <h4>{TYPE_LABELS[element.type]}{element.type === 'shape' ? ` · ${SHAPE_LABELS[element.shape]}` : ''}</h4>
        <div className="cv-button-row">
          <button type="button" className="cv-icon-button" onClick={duplicate} title="Duplicate (Ctrl+D)" aria-label="Duplicate"><Copy size={14} /></button>
          <button type="button" className="cv-icon-button" onClick={() => toggle('locked')} title={element.locked ? 'Unlock' : 'Lock'} aria-label={element.locked ? 'Unlock' : 'Lock'}>{element.locked ? <Lock size={14} /> : <LockOpen size={14} />}</button>
          <button type="button" className="cv-icon-button" onClick={() => toggle('hidden')} title={element.hidden ? 'Show' : 'Hide'} aria-label={element.hidden ? 'Show' : 'Hide'}>{element.hidden ? <EyeOff size={14} /> : <Eye size={14} />}</button>
          <button type="button" className="cv-icon-button is-danger" onClick={remove} title="Delete" aria-label="Delete"><Trash2 size={14} /></button>
        </div>
      </div>
      {element.locked && <p className="cv-hint">Locked — unlock to move or edit it on the canvas.</p>}
      {mandatory(element) && <p className="cv-hint cv-required-note">Required on every certificate. You can move, resize and restyle it, but it must stay visible.</p>}

      <h5>Position &amp; size (pt)</h5>
      <div className="cv-field-grid is-4">
        <Field label="X"><NumberInput value={element.x} onChange={set('x')} /></Field>
        <Field label="Y"><NumberInput value={element.y} onChange={set('y')} /></Field>
        <Field label="W"><NumberInput value={element.w} min={1} onChange={set('w')} /></Field>
        <Field label="H"><NumberInput value={element.h} min={0.5} onChange={set('h')} /></Field>
        {element.type !== 'qr' && <Field label="Rotate °"><NumberInput value={element.rotation} min={-360} max={360} onChange={set('rotation')} /></Field>}
        {element.type !== 'qr' && <Field label="Opacity %"><NumberInput value={Math.round(element.opacity * 100)} min={0} max={100} onChange={(value) => patch({ opacity: value / 100 })} /></Field>}
      </div>
      <AlignBar doAlign={doAlign} />
      <div className="cv-button-row">
        <button type="button" className="portal-small-button" onClick={() => order('front')} title="Bring to front"><ArrowUpToLine size={14} /> Front</button>
        <button type="button" className="portal-small-button" onClick={() => order('forward')} title="Bring forward"><ChevronUp size={14} /></button>
        <button type="button" className="portal-small-button" onClick={() => order('backward')} title="Send backward"><ChevronDown size={14} /></button>
        <button type="button" className="portal-small-button" onClick={() => order('back')} title="Send to back"><ArrowDownToLine size={14} /> Back</button>
      </div>
      <Field label="Layer name" wide><input value={element.name || ''} maxLength={80} placeholder={elementLabel(element)} onChange={(event) => patch({ name: event.target.value })} /></Field>

      {element.type === 'text' && (
        <>
          <h5>Text</h5>
          <Field label="Content (use {{fields}})" wide><textarea rows={3} value={element.text} onChange={(event) => patch({ text: event.target.value })} /></Field>
          <div className="cv-chip-list is-small">
            {Object.entries(options.placeholders).map(([key, label]) => (
              <button key={key} type="button" className="cv-chip" title={label} onClick={() => patch({ text: `${element.text}${element.text && !element.text.endsWith(' ') && !element.text.endsWith('\n') ? ' ' : ''}{{${key}}}` })}>{`{{${key}}}`}</button>
            ))}
          </div>
          <div className="cv-field-grid">
            <Field label="Font" wide><select value={element.font} onChange={(event) => patch({ font: event.target.value })}>{fontOptions}</select></Field>
            <Field label="Size"><NumberInput value={element.size} min={4} max={160} step={0.5} onChange={(value) => patch({ size: value, minSize: Math.min(element.minSize, value) })} /></Field>
            <Field label="Shrink to"><NumberInput value={element.minSize} min={4} max={element.size} step={0.5} onChange={set('minSize')} /></Field>
            <Field label="Letter spacing"><NumberInput value={element.tracking} min={-0.1} max={1} step={0.01} onChange={set('tracking')} /></Field>
            <Field label="Line height"><NumberInput value={element.lineHeight} min={0.8} max={3} step={0.05} onChange={set('lineHeight')} /></Field>
            <Field label="Align"><select value={element.align} onChange={(event) => patch({ align: event.target.value })}><option value="left">Left</option><option value="center">Centre</option><option value="right">Right</option></select></Field>
            <Field label="Vertical"><select value={element.valign} onChange={(event) => patch({ valign: event.target.value })}><option value="top">Top</option><option value="middle">Middle</option><option value="bottom">Bottom</option></select></Field>
            <Field label="Case"><select value={element.transform} onChange={(event) => patch({ transform: event.target.value })}><option value="none">As typed</option><option value="upper">UPPERCASE</option></select></Field>
            <Field label="Colour" wide><ColorInput value={element.color} onChange={set('color')} /></Field>
          </div>
          <Swatches onPick={set('color')} />
        </>
      )}

      {element.type === 'image' && (
        <>
          <h5>Image</h5>
          <div className="cv-image-preview"><img src={assetUrl(element.src)} alt="" /></div>
          <div className="cv-button-row">
            <button type="button" className="portal-small-button" onClick={replaceImage}><ImagePlus size={14} /> Replace image</button>
          </div>
          <Field label="Or use" wide>
            <select value={element.src} onChange={(event) => {
              const asset = [...options.assets, ...uploads].find((item) => item.src === event.target.value)
              patch({ src: event.target.value, natural: asset?.natural || naturals[event.target.value], crop: null })
            }}>
              {[...options.assets, ...uploads].map((asset) => <option key={asset.src} value={asset.src}>{asset.label || asset.name || 'Uploaded image'}</option>)}
              {![...options.assets, ...uploads].some((asset) => asset.src === element.src) && <option value={element.src}>Current image</option>}
            </select>
          </Field>
          <div className="cv-field-grid">
            <Field label="Fit"><select value={element.fit} onChange={(event) => patch({ fit: event.target.value })}><option value="contain">Fit inside</option><option value="cover">Fill &amp; crop</option><option value="fill">Stretch</option></select></Field>
          </div>
          <h5>Crop (% of the image)</h5>
          <div className="cv-field-grid is-4">
            {['x', 'y', 'w', 'h'].map((key) => {
              const crop = element.crop || { x: 0, y: 0, w: 1, h: 1 }
              return (
                <Field key={key} label={{ x: 'Left', y: 'Top', w: 'Width', h: 'Height' }[key]}>
                  <NumberInput value={Math.round(crop[key] * 100)} min={key === 'w' || key === 'h' ? 5 : 0} max={key === 'w' || key === 'h' ? 100 : 95} onChange={(value) => {
                    const next = { ...crop, [key]: value / 100 }
                    next.w = Math.min(next.w, 1 - next.x)
                    next.h = Math.min(next.h, 1 - next.y)
                    patch({ crop: next.x === 0 && next.y === 0 && next.w === 1 && next.h === 1 ? null : next })
                  }} />
                </Field>
              )
            })}
          </div>
          {element.crop && <button type="button" className="portal-small-button" onClick={() => patch({ crop: null })}>Reset crop</button>}
        </>
      )}

      {element.type === 'shape' && (
        <>
          <h5>Style</h5>
          <div className="cv-field-grid">
            {element.shape !== 'line' && <Field label="Fill" wide><ColorInput value={element.fill} allowNone onChange={set('fill')} /></Field>}
            <Field label={element.shape === 'laurel' ? 'Stem' : 'Outline'} wide><ColorInput value={element.stroke} allowNone onChange={set('stroke')} /></Field>
            <Field label="Outline width"><NumberInput value={element.strokeWidth} min={0} max={60} step={0.1} onChange={set('strokeWidth')} /></Field>
            {element.shape === 'rect' && <Field label="Corner radius"><NumberInput value={element.radius} min={0} max={400} onChange={set('radius')} /></Field>}
            {element.shape === 'star' && <Field label="Points"><NumberInput value={element.starPoints} min={3} max={24} onChange={(value) => patch({ starPoints: Math.round(value) })} /></Field>}
            {element.shape === 'star' && <Field label="Inner ratio"><NumberInput value={element.innerRatio} min={0.1} max={0.95} step={0.01} onChange={set('innerRatio')} /></Field>}
            {element.shape === 'laurel' && <Field label="Leaves"><NumberInput value={element.leaves} min={3} max={20} onChange={(value) => patch({ leaves: Math.round(value) })} /></Field>}
            {element.shape === 'laurel' && <Field label="Direction"><select value={element.direction} onChange={(event) => patch({ direction: event.target.value })}><option value="left">Left sprig</option><option value="right">Right sprig</option></select></Field>}
          </div>
          <div className="cv-checks">
            {(element.shape === 'rect' || element.shape === 'ellipse') && <label><input type="checkbox" checked={element.double} onChange={(event) => patch({ double: event.target.checked })} /> Double outline</label>}
            <label><input type="checkbox" checked={element.dash} onChange={(event) => patch({ dash: event.target.checked })} /> Dashed</label>
          </div>
          <Swatches onPick={(color) => patch(element.shape === 'line' ? { stroke: color } : element.fill ? { fill: color } : { stroke: color })} />
        </>
      )}

      {element.type === 'qr' && (
        <>
          <h5>Verification QR code</h5>
          <p className="cv-hint">Encodes this certificate&apos;s public verification address, generated by the server. Keep it at least {Math.round(options.limits.qr_min)} pt (about 2 cm). It always prints dark on white.</p>
          <div className="cv-field-grid">
            <Field label="Label" wide><input value={element.label} maxLength={60} onChange={(event) => patch({ label: event.target.value })} /></Field>
            <Field label="Label size"><NumberInput value={element.labelSize} min={5} max={16} step={0.5} onChange={set('labelSize')} /></Field>
            <Field label="Label font"><select value={element.labelFont} onChange={(event) => patch({ labelFont: event.target.value })}>{fontOptions}</select></Field>
            <Field label="Label colour" wide><ColorInput value={element.labelColor} onChange={set('labelColor')} /></Field>
            <Field label="Code colour (dark only)" wide><ColorInput value={element.dark} onChange={(value) => patch({ dark: value })} /></Field>
          </div>
          <div className="cv-checks"><label><input type="checkbox" checked={element.card} onChange={(event) => patch({ card: event.target.checked })} /> White card behind the code</label></div>
          {element.card && <Field label="Card outline" wide><ColorInput value={element.cardStroke} allowNone onChange={set('cardStroke')} /></Field>}
        </>
      )}

      {element.type === 'signatures' && (
        <>
          <h5>Signatures</h5>
          <p className="cv-hint">Each program&apos;s configured signatories fill this row in equal columns (up to six).</p>
          <div className="cv-field-grid">
            <Field label="Name font" wide><select value={element.font} onChange={(event) => patch({ font: event.target.value })}>{fontOptions}</select></Field>
            <Field label="Name size"><NumberInput value={element.nameSize} min={6} max={30} step={0.5} onChange={set('nameSize')} /></Field>
            <Field label="Role size"><NumberInput value={element.designationSize} min={5} max={20} step={0.5} onChange={set('designationSize')} /></Field>
            <Field label="Role font" wide><select value={element.designationFont} onChange={(event) => patch({ designationFont: event.target.value })}>{fontOptions}</select></Field>
            <Field label="Name colour" wide><ColorInput value={element.color} onChange={set('color')} /></Field>
            <Field label="Role colour" wide><ColorInput value={element.mutedColor} onChange={set('mutedColor')} /></Field>
            <Field label="Line colour" wide><ColorInput value={element.lineColor} onChange={set('lineColor')} /></Field>
          </div>
          <div className="cv-checks">
            <label><input type="checkbox" checked={element.showLine} onChange={(event) => patch({ showLine: event.target.checked })} /> Signature lines</label>
            <label><input type="checkbox" checked={element.showImages} onChange={(event) => patch({ showImages: event.target.checked })} /> Signature images</label>
          </div>
        </>
      )}
    </section>
  )
}
