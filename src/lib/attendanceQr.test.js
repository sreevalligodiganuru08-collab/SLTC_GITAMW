import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  attendancePercentage,
  createScanGate,
  describeScanResult,
  isAttendancePayload,
  MAX_QR_IMAGE_BYTES,
  sniffImageType,
  validateQrImage,
} from './attendanceQr.js'

const TOKEN = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJ0123-_X'

function fakeFile(bytes, size = bytes.length) {
  return { size, slice: (start, end) => ({ arrayBuffer: async () => new Uint8Array(bytes).slice(start, end).buffer }) }
}

test('recognises SLTC attendance payloads only', () => {
  assert.equal(TOKEN.length, 43)
  assert.ok(isAttendancePayload(`SLTCBC1:${TOKEN}`))
  assert.ok(isAttendancePayload(`  SLTCBC1:${TOKEN}\n`))
  assert.ok(isAttendancePayload(TOKEN))
  for (const other of ['https://example.com', 'WIFI:S:lab;;', `SLTCBC1:${TOKEN}!`, TOKEN.slice(1), '', null, 42]) {
    assert.equal(isAttendancePayload(other), false, String(other))
  }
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
  assert.match(await validateQrImage(fakeFile([0x3c, 0x73, 0x76, 0x67, 0, 0, 0, 0, 0, 0, 0, 0])), /PNG, JPG or WEBP/)
})

test('scan gate ignores a pass that stays in front of the camera', () => {
  let clock = 0
  const gate = createScanGate({ cooldownMs: 4000, now: () => clock })
  assert.equal(gate.tryAccept('A'), true)
  assert.equal(gate.tryAccept('B'), false, 'one request at a time')
  gate.release()
  clock = 1000
  assert.equal(gate.tryAccept('A'), false, 'same pass within cooldown')
  clock = 4500
  assert.equal(gate.tryAccept('A'), false, 'still in view: cooldown restarts each time it is seen')
  assert.equal(gate.tryAccept('B'), true, 'next participant is accepted')
  gate.release()
  clock = 9000
  assert.equal(gate.tryAccept('A'), true, 'accepted again after leaving view for the cooldown')
  gate.reset()
  assert.equal(gate.tryAccept('A'), true)
})

test('describes every backend scan result', () => {
  assert.deepEqual(
    describeScanResult({ result: 'marked', detail: 'Attendance marked successfully.' }),
    { tone: 'success', title: 'Attendance marked successfully', detail: 'Attendance marked successfully.', result: 'marked' },
  )
  for (const [result, tone] of [['already_marked', 'warning'], ['session_closed', 'warning'], ['invalid', 'error'],
    ['wrong_bootcamp', 'error'], ['not_registered', 'error'], ['not_eligible', 'error'], ['revoked', 'error'], ['corrected', 'success']]) {
    assert.equal(describeScanResult({ result }).tone, tone, result)
  }
  assert.equal(describeScanResult(undefined, 'Network down').detail, 'Network down')
  assert.equal(describeScanResult({ detail: 'Request was throttled.' }).title, 'Scan failed')
})

test('attendance percentage matches the backend rounding', () => {
  assert.equal(attendancePercentage(2, 3), 66.7)
  assert.equal(attendancePercentage(0, 0), 0)
  assert.equal(attendancePercentage(5, 5), 100)
})
