import { CalendarClock, Check, CircleDashed, Clock3, X } from 'lucide-react'
import { STATUS_TONES, statusLabel, statusTone } from '../lib/statusTheme.js'

const ICONS = { completed: Check, draft: CircleDashed, pending: Clock3, rejected: X, upcoming: CalendarClock }

/**
 * Compact status indicator used across courses, bootcamps and hackathons.
 *   status  the raw backend value ("approved", "awaiting_payment", "ongoing", ...)
 *   label   optional display text; defaults to a readable form of the status
 *   tone    optional explicit tone when the status is derived in the UI
 *   className  the surrounding module's badge class (kept for layout/positioning)
 *   icon    optional Lucide icon to use instead of the tone's default symbol
 */
export default function StatusBadge({ status, label, tone, icon, className = 'portal-status-badge', children }) {
  const resolved = STATUS_TONES.includes(tone) ? tone : statusTone(status)
  const Icon = icon || ICONS[resolved]
  return (
    <span className={`${className} status-badge tone-${resolved}`.trim()}>
      {Icon ? <Icon size={12} strokeWidth={2.6} aria-hidden="true" /> : <span className="status-badge-dot" aria-hidden="true" />}
      <span>{children ?? label ?? statusLabel(status)}</span>
    </span>
  )
}
