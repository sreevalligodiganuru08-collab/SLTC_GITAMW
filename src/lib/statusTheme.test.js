import test from 'node:test'
import assert from 'node:assert/strict'
import { statusKey, statusLabel, statusTone } from './statusTheme.js'

test('backend values map to the approved tones', () => {
  for (const value of ['registration_open', 'in_progress', 'published', 'open']) assert.equal(statusTone(value), 'registration')
  for (const value of ['completed', 'ended', 'approved', 'submitted', 'successful', 'passed', 'present', 'issued']) assert.equal(statusTone(value), 'completed')
  for (const value of ['draft', 'unpublished']) assert.equal(statusTone(value), 'draft')
  for (const value of ['pending', 'awaiting_payment', 'processing', 'needs_changes', 'awaiting_quiz']) assert.equal(statusTone(value), 'pending')
  for (const value of ['rejected', 'failed', 'absent', 'revoked', 'late', 'cancelled']) assert.equal(statusTone(value), 'rejected')
  for (const value of ['closed', 'expired', 'not_started', 'not_submitted']) assert.equal(statusTone(value), 'closed')
  assert.equal(statusTone('ongoing'), 'live')
  assert.equal(statusTone('upcoming'), 'upcoming')
})

test('display text is normalised without touching the value', () => {
  assert.equal(statusKey('Awaiting Payment'), 'awaiting_payment')
  assert.equal(statusTone('Completed'), 'completed')
  assert.equal(statusLabel('awaiting_payment'), 'Awaiting payment')
  assert.equal(statusLabel('needs_changes'), 'Needs changes')
  assert.equal(statusLabel('approved'), 'Approved')
})

test('unknown values fall back to the quiet closed tone', () => {
  assert.equal(statusTone('something_new'), 'closed')
  assert.equal(statusTone(undefined), 'closed')
})
