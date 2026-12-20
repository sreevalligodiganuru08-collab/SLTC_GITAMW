// Framework-free helpers for bootcamp QR attendance (scanner and upload), unit-tested
// with `npm test`. The backend remains the only authority on whether a pass is valid.

export const QR_PAYLOAD_PREFIX = 'SLTCBC1:'
export const MAX_QR_IMAGE_BYTES = 5 * 1024 * 1024

// Quick local check so the scanner ignores unrelated QR codes (URLs, Wi-Fi codes)
// without calling the server. Mirrors parse_qr_payload in attendance_models.py.
export function isAttendancePayload(text) {
  if (typeof text !== 'string') return false
  const value = text.trim()
  const token = value.startsWith(QR_PAYLOAD_PREFIX) ? value.slice(QR_PAYLOAD_PREFIX.length) : value
  return /^[A-Za-z0-9_-]{43}$/.test(token)
}

const IMAGE_SIGNATURES = [
  { type: 'png', test: (b) => b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4e && b[3] === 0x47 },
  { type: 'jpeg', test: (b) => b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff },
  {
    type: 'webp',
    test: (b) => b[0] === 0x52 && b[1] === 0x49 && b[2] === 0x46 && b[3] === 0x46
      && b[8] === 0x57 && b[9] === 0x45 && b[10] === 0x42 && b[11] === 0x50,
  },
]

// Identify an image by its first bytes rather than its name or reported type.
export function sniffImageType(bytes) {
  const header = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes)
  if (header.length < 12) return null
  return IMAGE_SIGNATURES.find((signature) => signature.test(header))?.type || null
}

// Returns an error message, or '' when the file is an acceptable PNG/JPEG/WEBP image.
export async function validateQrImage(file) {
  if (!file) return 'Choose an image of the QR pass.'
  if (file.size === 0) return 'The selected file is empty.'
  if (file.size > MAX_QR_IMAGE_BYTES) return 'The image is larger than 5 MB. Use a smaller photo or screenshot.'
  const header = new Uint8Array(await file.slice(0, 12).arrayBuffer())
  if (!sniffImageType(header)) return 'Upload a PNG, JPG or WEBP image.'
  return ''
}

// Stops the camera from sending the same pass again and again while it stays in view.
// A payload is accepted once, then ignored until `cooldownMs` has passed since it was
// last seen. Only one request is allowed in flight at a time.
export function createScanGate({ cooldownMs = 4000, now = () => Date.now() } = {}) {
  const lastSeen = new Map()
  let busy = false
  return {
    tryAccept(payload) {
      const time = now()
      const previous = lastSeen.get(payload)
      lastSeen.set(payload, time)
      if (busy) return false
      if (previous !== undefined && time - previous < cooldownMs) return false
      busy = true
      return true
    },
    release() {
      busy = false
    },
    reset() {
      lastSeen.clear()
      busy = false
    },
  }
}

const RESULT_VIEW = {
  marked: { tone: 'success', title: 'Attendance marked successfully' },
  corrected: { tone: 'success', title: 'Attendance corrected' },
  already_marked: { tone: 'warning', title: 'Attendance already marked' },
  invalid: { tone: 'error', title: 'QR code is invalid' },
  wrong_bootcamp: { tone: 'error', title: 'QR code belongs to another bootcamp' },
  not_registered: { tone: 'error', title: 'Participant is not registered' },
  not_eligible: { tone: 'error', title: 'Registration does not qualify' },
  session_closed: { tone: 'warning', title: 'Session is closed' },
  revoked: { tone: 'error', title: 'QR pass revoked' },
}

// Turn an API response body (or a thrown error) into what the scanner panel shows.
export function describeScanResult(body, fallbackMessage = 'The scan could not be verified.') {
  const view = RESULT_VIEW[body?.result]
  if (!view) return { tone: 'error', title: 'Scan failed', detail: body?.detail || fallbackMessage }
  return { ...view, detail: body.detail || '', result: body.result }
}

export function attendancePercentage(present, total) {
  return total ? Math.round((present * 1000) / total) / 10 : 0
}
