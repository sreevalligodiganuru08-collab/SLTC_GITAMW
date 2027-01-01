// The one place that decides how a status looks. Backend values are only read here,
// never changed: each raw value (e.g. "awaiting_payment") maps to a tone and a label.
//
// Tones (colours live in status-colors.css):
//   registration  teal dot      Registration open / In progress / Published / Open
//   live          teal dot, pulsing   Ongoing / Live (an in-progress event)
//   completed     rose check    Completed / Ended / Approved / Submitted / Paid / Passed
//   draft         copper, dashed, hollow circle   Unpublished / Draft
//   pending       amber clock   Pending / Awaiting / Processing / Needs review
//   rejected      red cross     Rejected / Failed / Absent / Revoked / Late
//   closed        slate dot     Closed / Expired / Not started / Not submitted
//   upcoming      navy calendar Upcoming (SLTC navy, the brand colour)

export const STATUS_TONES = ['registration', 'live', 'completed', 'draft', 'pending', 'rejected', 'closed', 'upcoming']

const TONE_BY_STATUS = {
  // registration open / in progress
  registration: 'registration', registration_open: 'registration', open: 'registration', open_now: 'registration',
  in_progress: 'registration', active: 'registration', published: 'registration', accepting_joins: 'registration',
  ready: 'registration', late_allowed: 'registration', participating: 'registration', not_open_yet: 'draft',
  // live event
  ongoing: 'live', live: 'live',
  // completed / ended / positive outcomes
  completed: 'completed', ended: 'completed', approved: 'completed', submitted: 'completed', successful: 'completed',
  confirmed: 'completed', paid: 'completed', passed: 'completed', present: 'completed', issued: 'completed',
  used: 'completed', eligible: 'completed', reviewed: 'completed', evaluated: 'completed', accepted: 'completed',
  scored: 'completed', results_published: 'completed', edited: 'completed', verified: 'completed',
  // draft
  draft: 'draft', unpublished: 'draft',
  // pending
  pending: 'pending', awaiting_payment: 'pending', processing: 'pending', payment_processing: 'pending',
  recovery_needed: 'pending', needs_changes: 'pending', needs_review: 'pending', needs_evaluation: 'pending',
  awaiting_quiz: 'pending', to_review: 'pending', under_review: 'pending', submission_pending: 'pending',
  revision_required: 'pending', sent: 'pending', invitation_sent: 'pending',
  // rejected / failed
  rejected: 'rejected', failed: 'rejected', payment_failed: 'rejected', absent: 'rejected', cancelled: 'rejected',
  revoked: 'rejected', late: 'rejected', missed: 'rejected', declined: 'rejected',
  // closed
  closed: 'closed', expired: 'closed', payment_expired: 'closed', refunded: 'closed', not_started: 'closed',
  not_submitted: 'closed', not_marked: 'closed', not_joined: 'closed', locked: 'upcoming', not_issued: 'closed', disabled: 'closed', unavailable: 'closed',
  // upcoming
  upcoming: 'upcoming', scheduled: 'upcoming', not_open: 'upcoming', no_activities: 'closed',
}

const LABEL_BY_STATUS = {
  in_progress: 'In progress', awaiting_payment: 'Awaiting payment', payment_processing: 'Payment processing',
  recovery_needed: 'Order recovery needed', needs_changes: 'Needs changes', awaiting_quiz: 'Awaiting quiz',
  late_allowed: 'Late allowed', not_started: 'Not started', not_submitted: 'Not submitted', not_marked: 'Not marked',
  not_issued: 'Not issued', not_joined: 'Not joined', to_review: 'To review', needs_evaluation: 'Needs evaluation', payment_failed: 'Payment failed', payment_expired: 'Payment expired',
  registration: 'Registration open', registration_open: 'Registration open', ongoing: 'Ongoing', live: 'Live',
  under_review: 'Under review', submission_pending: 'Submission pending', revision_required: 'Revision required',
  missed: 'Missed', not_open: 'Not open yet', no_activities: 'No activities yet', sent: 'Invitation sent', invitation_sent: 'Invitation sent',
}

/** "Awaiting payment" / "awaiting-payment" / "awaiting_payment" all become "awaiting_payment". */
export function statusKey(value) {
  return String(value ?? '').trim().toLowerCase().replace(/[\s-]+/g, '_')
}

export function statusTone(value) {
  return TONE_BY_STATUS[statusKey(value)] || 'closed'
}

export function statusLabel(value) {
  const key = statusKey(value)
  if (LABEL_BY_STATUS[key]) return LABEL_BY_STATUS[key]
  const words = key.replace(/_/g, ' ')
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : ''
}
