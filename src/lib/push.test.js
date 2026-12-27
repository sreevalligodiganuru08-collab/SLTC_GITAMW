import test from 'node:test'
import assert from 'node:assert/strict'
import { moodOf, tabFromUrl, urlBase64ToUint8Array } from './push.js'

test('VAPID public key decodes to a 65-byte P-256 point', () => {
  const key = 'BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM'
  const bytes = urlBase64ToUint8Array(key)
  assert.equal(bytes.length, 65)
  assert.equal(bytes[0], 4)
})

test('notification links open only known portal tabs', () => {
  assert.equal(tabFromUrl('/portal?open=hackathons'), 'hackathons')
  assert.equal(tabFromUrl('/portal?open=certificates'), 'certificates')
  assert.equal(tabFromUrl('/portal?open=javascript:alert(1)'), '')
  assert.equal(tabFromUrl('/portal'), '')
})

test('unknown moods fall back to gentle', () => {
  assert.equal(moodOf({ mood: 'urgent' }), 'urgent')
  assert.equal(moodOf({ mood: 'nonsense' }), 'gentle')
  assert.equal(moodOf(null), 'gentle')
})

test('push and inbox copies of a notification share one toast key', async () => {
  const { inboxToast, toastKey } = await import('./push.js')
  const item = { id: 7, title: 'Task approved: Week 1', message: 'Nice work! Score: 9/10.', mood: 'celebrate', emoji: '🎉', line: 'Cue the confetti! 🎊', tab: 'courses' }
  const pushed = { title: '🎉 Task approved: Week 1', heading: 'Task approved: Week 1', message: 'Nice work! Score: 9/10.' }
  assert.equal(toastKey(inboxToast(item)), toastKey(pushed))
  assert.equal(inboxToast(item).url, '/portal?open=courses')
})

test('timeAgo reads naturally', async () => {
  const { timeAgo } = await import('./push.js')
  const now = Date.parse('2026-12-27T12:00:00Z')
  assert.equal(timeAgo('2026-12-27T11:59:50Z', now), 'just now')
  assert.equal(timeAgo('2026-12-27T11:50:00Z', now), '10 min ago')
  assert.equal(timeAgo('2026-12-27T09:00:00Z', now), '3 h ago')
})
