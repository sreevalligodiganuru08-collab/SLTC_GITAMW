import { memo } from 'react'
import { laurelGeometry, qrSquare, resolveText, signatureColumns, starPoints, textLines, wrap, textWidth } from '../../../lib/certificateCanvas.js'

// Draws one canvas element as SVG, mirroring the ReportLab drawers in
// backend/sltc_portal/certificate_canvas.py (same coordinates, line breaks and font sizes).

const QR_MIN = 56

export function assetUrl(src) {
  if (!src) return ''
  if (src.startsWith('asset:')) return `/api/certificate-canvas/assets/builtin/${src.slice(6)}.png`
  if (src.startsWith('file:')) return `/api/certificate-canvas/assets/file/${src.slice(5).split('/').slice(1).join('/')}`
  return ''
}

export const fontFamily = (metrics, key) => `"${metrics[key]?.family || 'SLTC inter'}", serif`

function TextElement({ element, ctx }) {
  const metrics = ctx.fonts[element.font] || ctx.fonts.inter
  const raw = ctx.mode === 'fields' ? element.text : resolveText(element.text, ctx.values)
  if (!raw.trim()) return ctx.mode === 'fields' ? null : <rect width={element.w} height={element.h} fill="none" className="cv-empty-outline" />
  const { size, lines } = textLines(metrics, element, element.transform === 'upper' ? raw.toUpperCase() : raw, ctx.ascent)
  return (
    <g fill={element.color} fontFamily={fontFamily(ctx.fonts, element.font)} fontSize={size} letterSpacing={element.tracking * size} style={{ fontKerning: 'none' }}>
      {lines.map((line, index) => line.text && (
        <text key={index} x={line.x} y={line.baseline} xmlSpace="preserve">{line.text}</text>
      ))}
    </g>
  )
}

function ImageElement({ element, ctx }) {
  const url = assetUrl(element.src)
  const natural = ctx.naturals[element.src] || element.natural || [element.w, element.h]
  const crop = element.crop || { x: 0, y: 0, w: 1, h: 1 }
  const imageW = natural[0] * crop.w
  const imageH = natural[1] * crop.h
  let drawX = 0
  let drawY = 0
  let drawW = element.w
  let drawH = element.h
  if (element.fit !== 'fill') {
    const scale = (element.fit === 'cover' ? Math.max : Math.min)(element.w / imageW, element.h / imageH)
    drawW = imageW * scale
    drawH = imageH * scale
    drawX = (element.w - drawW) / 2
    drawY = (element.h - drawH) / 2
  }
  const clipId = `clip-${element.id}`
  return (
    <g clipPath={element.fit === 'cover' ? `url(#${clipId})` : undefined}>
      {element.fit === 'cover' && <clipPath id={clipId}><rect width={element.w} height={element.h} /></clipPath>}
      <svg x={drawX} y={drawY} width={drawW} height={drawH} viewBox={`${crop.x * natural[0]} ${crop.y * natural[1]} ${imageW} ${imageH}`} preserveAspectRatio="none" overflow="hidden">
        <image href={url} width={natural[0]} height={natural[1]} preserveAspectRatio="none" />
      </svg>
    </g>
  )
}

function ShapeElement({ element }) {
  const { w, h, fill, stroke, strokeWidth: width, shape } = element
  const doStroke = stroke && width > 0
  const common = {
    stroke: doStroke ? stroke : 'none',
    strokeWidth: doStroke ? width : 0,
    strokeDasharray: doStroke && element.dash ? `${Math.max(width * 3, 2)} ${Math.max(width * 2, 2)}` : undefined,
  }
  const paint = { ...common, fill: fill || 'none' }
  if (shape === 'rect' || shape === 'ellipse') {
    const outline = (inset, filled) => {
      const props = { ...common, fill: filled && fill ? fill : 'none' }
      if (shape === 'rect') {
        const radius = Math.max(0, element.radius - inset)
        return <rect x={inset} y={inset} width={Math.max(0, w - 2 * inset)} height={Math.max(0, h - 2 * inset)} rx={radius} ry={radius} {...props} />
      }
      return <ellipse cx={w / 2} cy={h / 2} rx={Math.max(0, w / 2 - inset)} ry={Math.max(0, h / 2 - inset)} {...props} />
    }
    return <>{outline(0, true)}{element.double && doStroke && outline(width * 3, false)}</>
  }
  if (shape === 'line') return doStroke ? <line x1={0} y1={h / 2} x2={w} y2={h / 2} {...common} /> : null
  if (shape === 'polygon' || shape === 'star') {
    const points = shape === 'polygon' ? element.points.map(([px, py]) => [px * w, py * h]) : starPoints(element)
    return <polygon points={points.map((point) => point.join(',')).join(' ')} {...paint} strokeLinejoin="miter" />
  }
  if (shape === 'laurel') {
    const { stem, leaves } = laurelGeometry(element)
    return (
      <>
        {doStroke && <polyline points={stem.map((point) => point.join(',')).join(' ')} {...common} fill="none" />}
        {fill && leaves.map(([cx, cy, length, leafW, angle], index) => (
          <ellipse key={index} cx={cx} cy={cy} rx={length / 2} ry={leafW / 2} fill={fill} transform={`rotate(${angle} ${cx} ${cy})`} />
        ))}
      </>
    )
  }
  return null
}

export function QrModules({ qr, x, y, size, dark }) {
  const count = qr.modules.length + qr.border * 2
  const cell = size / count
  let d = ''
  qr.modules.forEach((row, r) => row.forEach((on, c) => {
    if (on) d += `M${(c + qr.border) * cell} ${(r + qr.border) * cell}h${cell}v${cell}h-${cell}z`
  }))
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect width={size} height={size} fill="#FFFFFF" />
      <path d={d} fill={dark} shapeRendering="crispEdges" />
    </g>
  )
}

function QrElement({ element, ctx }) {
  const { w, h } = element
  const side = Math.max(qrSquare(element), QR_MIN)
  const labelMetrics = ctx.fonts[element.labelFont] || ctx.fonts.inter
  const labelW = element.label ? textWidth(labelMetrics, element.label, element.labelSize, 0) : 0
  return (
    <>
      {element.card && (
        <rect x={-5} y={-5} width={w + 10} height={h + 10} rx={4} fill={element.cardFill || '#FFFFFF'}
          stroke={element.cardStroke || 'none'} strokeWidth={element.cardStroke ? 0.7 : 0} />
      )}
      <QrModules qr={ctx.qr} x={(w - side) / 2} y={0} size={side} dark={element.dark} />
      {element.label && (
        <text x={(w - labelW) / 2} y={side + element.labelSize * 1.35} fill={element.labelColor} fontFamily={fontFamily(ctx.fonts, element.labelFont)}
          fontSize={element.labelSize} style={{ fontKerning: 'none' }} xmlSpace="preserve">{element.label}</text>
      )}
    </>
  )
}

function SignaturesElement({ element, ctx }) {
  const rows = (ctx.signatories || []).filter(Boolean).slice(0, 6)
  if (!rows.length) return <rect width={element.w} height={element.h} fill="none" className="cv-empty-outline" />
  const nameMetrics = ctx.fonts[element.font] || ctx.fonts.inter
  const roleMetrics = ctx.fonts[element.designationFont] || ctx.fonts.inter
  const lineY = element.h * 0.52
  return signatureColumns(element, rows.length).map(([left, slot], index) => {
    const row = rows[index]
    const centre = left + slot / 2
    const half = Math.min(slot / 2 - 10, 92)
    const name = String(row.name || '')
    let size = element.nameSize
    while (textWidth(nameMetrics, name, size, 0) > slot - 8 && size > 6) size -= 0.25
    const roleSize = element.designationSize
    const roles = wrap(roleMetrics, String(row.designation || ''), roleSize, slot - 8, 0).slice(0, 2)
    let roleY = lineY + size * 1.15 + roleSize * 1.35
    return (
      <g key={index}>
        {element.showLine && <line x1={centre - half} y1={lineY} x2={centre + half} y2={lineY} stroke={element.lineColor} strokeWidth={0.9} />}
        <text x={centre - textWidth(nameMetrics, name, size, 0) / 2} y={lineY + size * 1.15} fill={element.color} fontFamily={fontFamily(ctx.fonts, element.font)}
          fontSize={size} style={{ fontKerning: 'none' }} xmlSpace="preserve">{name}</text>
        {roles.map((line, lineIndex) => {
          const y = roleY
          roleY += roleSize * 1.2
          return (
            <text key={lineIndex} x={centre - textWidth(roleMetrics, line, roleSize, 0) / 2} y={y} fill={element.mutedColor}
              fontFamily={fontFamily(ctx.fonts, element.designationFont)} fontSize={roleSize} style={{ fontKerning: 'none' }} xmlSpace="preserve">{line}</text>
          )
        })}
      </g>
    )
  })
}

const DRAW = { text: TextElement, image: ImageElement, shape: ShapeElement, qr: QrElement, signatures: SignaturesElement }

// One element, positioned and rotated about its centre like the PDF.
export const CanvasElement = memo(function CanvasElement({ element, ctx, hidden }) {
  const Draw = DRAW[element.type]
  if (!Draw) return null
  const rotation = element.type === 'qr' ? 0 : element.rotation || 0
  const cx = element.w / 2
  const cy = element.h / 2
  const opacity = element.type === 'qr' ? 1 : element.opacity
  return (
    <g data-element={element.id} transform={`translate(${element.x} ${element.y})${rotation ? ` rotate(${rotation} ${cx} ${cy})` : ''}`}
      opacity={hidden ? 0.18 : opacity} className={hidden ? 'cv-hidden-element' : undefined}>
      <Draw element={element} ctx={ctx} />
    </g>
  )
})
