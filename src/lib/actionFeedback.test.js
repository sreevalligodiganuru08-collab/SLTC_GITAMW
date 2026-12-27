import test from 'node:test'
import assert from 'node:assert/strict'
import { MESSAGE_SELECTOR, cleanText, lineFor, toneOf } from './actionFeedback.js'

test('error and success messages are told apart by their class', () => {
  assert.equal(toneOf(['portal-error']), 'error')
  assert.equal(toneOf(['portal-alert', 'portal-alert-error']), 'error')
  assert.equal(toneOf(['ep-alert', 'error']), 'error')
  assert.equal(toneOf(['ep-scan-result', 'success']), 'success')
  assert.equal(toneOf(['portal-success']), 'success')
})

test('warnings and plain notes are not popped up', () => {
  assert.ok(!MESSAGE_SELECTOR.includes('.ep-alert.warning'))
  assert.ok(!/\.portal-alert(,|$)/.test(MESSAGE_SELECTOR))
})

test('message text is tidied and the playful line is stable', () => {
  assert.equal(cleanText('  Registered\n\n for   Bootcamp '), 'Registered for Bootcamp')
  assert.equal(cleanText('x'.repeat(300)).length, 220)
  assert.equal(lineFor('error', 'Seats full'), lineFor('error', 'Seats full'))
  assert.match(lineFor('success', 'Saved'), /\S/)
})
