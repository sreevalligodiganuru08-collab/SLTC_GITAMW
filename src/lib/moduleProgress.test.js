import assert from 'node:assert/strict'
import test from 'node:test'
import { TRACKING_MATCHES, filterCounts, submissionStatus } from './moduleProgress.js'
import { statusLabel, statusTone } from './statusTheme.js'

const row = (overrides) => ({
  module_status: 'not_started', required_total: 2, completed_count: 0, pending_count: 2,
  under_review: 0, revision_required: 0, has_submissions: false, ...overrides,
})

test('filters sort learners by module progress and submissions', () => {
  const rows = [
    row({}),
    row({ module_status: 'in_progress', completed_count: 1, pending_count: 1, has_submissions: true, under_review: 1 }),
    row({ module_status: 'submission_pending', completed_count: 1, pending_count: 1, has_submissions: true, revision_required: 1 }),
    row({ module_status: 'completed', completed_count: 2, pending_count: 0, has_submissions: true, under_review: 2 }),
    row({ module_status: 'no_activities', required_total: 0, pending_count: 0 }),
  ]
  assert.deepEqual(filterCounts(rows), {
    all: 5, not_started: 2, in_progress: 2, pending: 3, submitted: 3, under_review: 2, completed: 1,
  })
  assert.equal(TRACKING_MATCHES.completed(rows[3]), true)
  assert.equal(TRACKING_MATCHES.pending(rows[3]), false)
})

test('submission status explains what the Lead must look at first', () => {
  assert.deepEqual(submissionStatus(row({ required_total: 0 })), ['no_activities', 'No activities'])
  assert.deepEqual(submissionStatus(row({ revision_required: 1, under_review: 1 })), ['revision_required', '1 revision requested'])
  assert.deepEqual(submissionStatus(row({ under_review: 2, pending_count: 0 })), ['under_review', '2 under review'])
  assert.deepEqual(submissionStatus(row({ pending_count: 0, has_submissions: true })), ['submitted', 'All submitted'])
  assert.deepEqual(submissionStatus(row({ has_submissions: true })), ['in_progress', 'Partly submitted'])
  assert.deepEqual(submissionStatus(row({})), ['not_started', 'Nothing submitted'])
})

test('module and activity statuses use the approved badge tones', () => {
  assert.equal(statusTone('under_review'), 'pending')
  assert.equal(statusTone('revision_required'), 'pending')
  assert.equal(statusTone('submission_pending'), 'pending')
  assert.equal(statusTone('missed'), 'rejected')
  assert.equal(statusTone('not_open'), 'upcoming')
  assert.equal(statusTone('completed'), 'completed')
  assert.equal(statusTone('in_progress'), 'registration')
  assert.equal(statusLabel('revision_required'), 'Revision required')
})
