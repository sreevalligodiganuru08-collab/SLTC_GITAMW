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
