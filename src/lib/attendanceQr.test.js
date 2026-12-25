import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  createScanGate,
  describeScanResult,
  formatCountdown,
  formatJoinCode,
  isPassPayload,
  joinCodeFrom,
  joinUrl,
  MAX_QR_IMAGE_BYTES,
  remainingMs,
  sniffImageType,
  validateQrImage,
} from './attendanceQr.js'

const TOKEN = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJ0123-_X'

function fakeFile(bytes, size = bytes.length) {
  return { size, slice: (start, end) => ({ arrayBuffer: async () => new Uint8Array(bytes).slice(start, end).buffer }) }
}

test('recognises SLTC personal passes only', () => {
  assert.equal(TOKEN.length, 43)
  assert.ok(isPassPayload(`SLTCAP1:${TOKEN}`))
  assert.ok(isPassPayload(`  SLTCAP1:${TOKEN}\n`))
  assert.ok(isPassPayload(TOKEN))
  for (const other of ['https://example.com', 'WIFI:S:lab;;', `SLTCAP1:${TOKEN}!`, `SLTCBC1:${TOKEN}`, TOKEN.slice(1), '', null, 42]) {
    assert.equal(isPassPayload(other), false, String(other))
  }
})

test('extracts join codes from typed codes, session QR links and rejects the rest', () => {
  assert.equal(joinCodeFrom('ABCD2345'), 'ABCD2345')
  assert.equal(joinCodeFrom(' abcd-2345 '), 'ABCD2345')
  assert.equal(joinCodeFrom('https://portal.example/?bootcamp_join=ABCD2345'), 'ABCD2345')
  assert.equal(joinCodeFrom('https://portal.example/?x=1&bootcamp_join=abcd2345&y=2#top'), 'ABCD2345')
  for (const bad of ['ABCD234', 'ABCD23450', 'ABCD0OI1', 'https://example.com', '', null]) {
    assert.equal(joinCodeFrom(bad), '', String(bad))
  }
  assert.equal(joinUrl('https://portal.example/', 'ABCD2345'), 'https://portal.example/?bootcamp_join=ABCD2345')
  assert.equal(formatJoinCode('ABCD2345'), 'ABCD-2345')
})

test('countdowns follow the server clock', () => {
  const received = 1_000_000
  // The server is 5 s ahead of the browser; the deadline is 60 s after server time.
  const server = new Date(received + 5000).toISOString()
  const deadline = new Date(received + 65000).toISOString()
  assert.equal(remainingMs(deadline, server, received, received), 60000)
  assert.equal(remainingMs(deadline, server, received, received + 30000), 30000)
  assert.equal(remainingMs(null, server, received), null)
  assert.equal(formatCountdown(61000), '01:01')
  assert.equal(formatCountdown(3_661_000), '1:01:01')
  assert.equal(formatCountdown(-5), '00:00')
})

test('identifies images by content, not name', () => {
  const pad = (bytes) => [...bytes, ...new Array(12).fill(0)].slice(0, 12)
  assert.equal(sniffImageType(pad([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])), 'png')
  assert.equal(sniffImageType(pad([0xff, 0xd8, 0xff, 0xe0])), 'jpeg')
  assert.equal(sniffImageType([0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0, 0x57, 0x45, 0x42, 0x50]), 'webp')
  assert.equal(sniffImageType(pad([0x25, 0x50, 0x44, 0x46])), null) // a PDF renamed to .png
  assert.equal(sniffImageType([0x89, 0x50]), null)
})

test('validates uploaded QR images', async () => {
  const png = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0]
  assert.equal(await validateQrImage(fakeFile(png)), '')
  assert.match(await validateQrImage(null), /Choose/)
  assert.match(await validateQrImage(fakeFile([], 0)), /empty/)
  assert.match(await validateQrImage(fakeFile(png, MAX_QR_IMAGE_BYTES + 1)), /5 MB/)
  assert.match(await validateQrImage(fakeFile([0x25, 0x50, 0x44, 0x46, 0, 0, 0, 0, 0, 0, 0, 0])), /PNG, JPG or WEBP/)
})

test('scan gate stops repeated submissions of the same code', () => {
  let clock = 0
  const gate = createScanGate({ cooldownMs: 4000, now: () => clock })
  assert.equal(gate.tryAccept('A'), true)
  assert.equal(gate.tryAccept('B'), false) // one request at a time
  gate.release()
  clock = 1000
  assert.equal(gate.tryAccept('A'), false) // same code still in view
  assert.equal(gate.tryAccept('C'), true) // a different code goes through
  gate.release()
  clock = 9000
  assert.equal(gate.tryAccept('A'), true)
  gate.reset()
  assert.equal(gate.tryAccept('A'), true)
})

test('describes every verification result', () => {
  for (const result of ['marked', 'already_marked', 'invalid', 'wrong_session', 'wrong_student', 'expired', 'incomplete', 'session_closed']) {
    const view = describeScanResult({ result, detail: 'x' })
    assert.ok(['success', 'warning', 'error'].includes(view.tone), result)
    assert.equal(view.result, result)
  }
  assert.equal(describeScanResult(null, 'Network down').detail, 'Network down')
  assert.equal(describeScanResult({ result: 'unknown' }).tone, 'error')
})
