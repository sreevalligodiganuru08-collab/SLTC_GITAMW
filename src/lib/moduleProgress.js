/**
 * Filters and labels for the Lead's "Student progress & submissions" table.
 * Rows come from GET /api/courses/<id>/submission-tracking/ (backend course_completion.py).
 */

export const TRACKING_FILTERS = [
  ['all', 'All students'],
  ['not_started', 'Not started'],
  ['in_progress', 'In progress'],
  ['pending', 'Pending submissions'],
  ['submitted', 'Submitted'],
  ['under_review', 'Under review'],
  ['completed', 'Completed'],
]

export const TRACKING_MATCHES = {
  all: () => true,
  not_started: (row) => row.module_status === 'not_started' || row.module_status === 'no_activities',
  in_progress: (row) => row.module_status === 'in_progress' || row.module_status === 'submission_pending',
  pending: (row) => row.pending_count > 0,
  submitted: (row) => row.has_submissions,
  under_review: (row) => row.under_review > 0,
  completed: (row) => row.module_status === 'completed',
}

export function filterCounts(rows) {
  return Object.fromEntries(TRACKING_FILTERS.map(([key]) => [key, rows.filter(TRACKING_MATCHES[key]).length]))
}

/** One readable submission status for a learner's row: [badge status, label]. */
export function submissionStatus(row) {
  if (!row.required_total) return ['no_activities', 'No activities']
  if (row.revision_required) return ['revision_required', `${row.revision_required} revision${row.revision_required === 1 ? '' : 's'} requested`]
  if (row.under_review) return ['under_review', `${row.under_review} under review`]
  if (!row.pending_count) return ['submitted', 'All submitted']
  if (row.has_submissions) return ['in_progress', 'Partly submitted']
  return ['not_started', 'Nothing submitted']
}
