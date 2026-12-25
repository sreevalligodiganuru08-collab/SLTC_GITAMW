// Framework-free helpers for bootcamp QR attendance (session QR, personal passes,
// scanner and upload), unit-tested with `npm test`. The backend remains the only
// authority on whether a code or pass is valid.

export const PASS_PAYLOAD_PREFIX = 'SLTCAP1:'
export const MAX_QR_IMAGE_BYTES = 5 * 1024 * 1024
export const JOIN_PARAM = 'bootcamp_join'
const JOIN_CODE_ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
const JOIN_CODE_LENGTH = 8

// Quick local check so the scanner ignores unrelated QR codes (URLs, Wi-Fi codes)
// without calling the server. Mirrors parse_pass_payload in attendance_models.py.
export function isPassPayload(text) {
  if (typeof text !== 'string') return false
  const value = text.trim()
  const token = value.startsWith(PASS_PAYLOAD_PREFIX) ? value.slice(PASS_PAYLOAD_PREFIX.length) : value
  return /^[A-Za-z0-9_-]{43}$/.test(token)
}

// The join code from a typed code, a scanned session QR or a join link; '' if none.
// Mirrors normalize_join_code in attendance_models.py.
export function joinCodeFrom(text) {
  if (typeof text !== 'string') return ''
  let value = text.trim()
  const marker = `${JOIN_PARAM}=`
  if (value.includes(marker)) value = value.split(marker)[1].split('&')[0].split('#')[0]
  value = value.toUpperCase().replace(/[-\s]/g, '')
  if (value.length !== JOIN_CODE_LENGTH || [...value].some((char) => !JOIN_CODE_ALPHABET.includes(char))) return ''
  return value
}

export function joinUrl(origin, code) {
  return `${origin.replace(/\/$/, '')}/?${JOIN_PARAM}=${encodeURIComponent(code)}`
}

export function formatJoinCode(code) {
  return code && code.length === JOIN_CODE_LENGTH ? `${code.slice(0, 4)}-${code.slice(4)}` : code || ''
}

// Milliseconds left until `deadline`, corrected by the gap between server and browser clocks.
export function remainingMs(deadline, serverTime, receivedAt, now = Date.now()) {
  if (!deadline) return null
  const skew = serverTime ? new Date(serverTime).getTime() - receivedAt : 0
  return new Date(deadline).getTime() - (now + skew)
}

export function formatCountdown(ms) {
  if (ms === null || ms === undefined) return ''
  const total = Math.max(0, Math.ceil(ms / 1000))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = total % 60
  const pad = (number) => String(number).padStart(2, '0')
  return hours ? `${hours}:${pad(minutes)}:${pad(seconds)}` : `${pad(minutes)}:${pad(seconds)}`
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

// Stops the camera from sending the same code again and again while it stays in view.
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
  marked: { tone: 'success', title: 'Attendance verified' },
  corrected: { tone: 'success', title: 'Attendance corrected' },
  already_marked: { tone: 'warning', title: 'Already marked' },
  invalid: { tone: 'error', title: 'Not a valid pass' },
  wrong_bootcamp: { tone: 'error', title: 'Pass is for another bootcamp' },
  wrong_session: { tone: 'error', title: 'Pass is for another session' },
  wrong_student: { tone: 'error', title: 'Pass belongs to another student' },
  expired: { tone: 'error', title: 'Pass expired' },
  incomplete: { tone: 'warning', title: 'Quiz not passed yet' },
  revoked: { tone: 'error', title: 'Pass revoked' },
  not_registered: { tone: 'error', title: 'Not registered' },
  not_eligible: { tone: 'error', title: 'Registration not approved' },
  session_closed: { tone: 'warning', title: 'Session is closed' },
  upload_disabled: { tone: 'warning', title: 'Self check-in is off' },
}

// Turn an API response body (or a thrown error's body) into what the scanner panel shows.
export function describeScanResult(body, fallbackMessage = 'The pass could not be verified.') {
  const view = RESULT_VIEW[body?.result]
  if (!view) return { tone: 'error', title: 'Verification failed', detail: body?.detail || fallbackMessage }
  return { ...view, detail: body.detail || '', result: body.result }
}

// Decode the QR code in an image file (lazy-loads the scanner library).
// zxing's detector misses a few percent of perfectly clean pass images (seen
// with html5-qrcode's scanFile as well). Every such miss tested decoded once
// the image was redrawn rotated or rescaled, so try those views in turn.
const DECODE_VIEWS = [
  {}, { rotate: 90 }, { scale: 0.7 }, { rotate: 180 }, { scale: 1.4 }, { rotate: 270 },
  { scale: 0.5 }, { scale: 0.85 }, { blur: 1 }, { rotate: 90, scale: 0.7 }, { rotate: 180, scale: 1.2 },
]

function drawView(bitmap, { rotate = 0, scale = 1, blur = 0 }) {
  const width = Math.max(1, Math.round(bitmap.width * scale))
  const height = Math.max(1, Math.round(bitmap.height * scale))
  const canvas = document.createElement('canvas')
  canvas.width = rotate % 180 ? height : width
  canvas.height = rotate % 180 ? width : height
  const context = canvas.getContext('2d')
  context.fillStyle = '#ffffff'
  context.fillRect(0, 0, canvas.width, canvas.height)
  if (blur) context.filter = `blur(${blur}px)`
  context.translate(canvas.width / 2, canvas.height / 2)
  context.rotate((rotate * Math.PI) / 180)
  context.drawImage(bitmap, -width / 2, -height / 2, width, height)
  return canvas
}

async function decodeThoroughly(file) {
  const zxingModule = await import('html5-qrcode/third_party/zxing-js.umd.js')
  const ZXing = zxingModule.BinaryBitmap ? zxingModule : zxingModule.default
  const hints = new Map([
    [ZXing.DecodeHintType.POSSIBLE_FORMATS, [ZXing.BarcodeFormat.QR_CODE]],
    [ZXing.DecodeHintType.TRY_HARDER, true],
  ])
  const bitmap = await createImageBitmap(file)
  try {
    for (const view of DECODE_VIEWS) {
      const canvas = drawView(bitmap, view)
      for (const Binarizer of [ZXing.HybridBinarizer, ZXing.GlobalHistogramBinarizer]) {
        try {
          const source = new ZXing.HTMLCanvasElementLuminanceSource(canvas)
          return new ZXing.MultiFormatReader().decode(new ZXing.BinaryBitmap(new Binarizer(source)), hints).getText()
        } catch {
          // Try the next binarizer or view.
        }
      }
    }
  } finally {
    bitmap.close?.()
  }
  return ''
}

export async function decodeQrImage(file, elementId) {
  try {
    const text = await decodeThoroughly(file)
    if (text) return text
  } catch {
    // Fall back to html5-qrcode below.
  }
  const { Html5Qrcode, Html5QrcodeSupportedFormats } = await import('html5-qrcode')
  const decoder = new Html5Qrcode(elementId, { verbose: false, formatsToSupport: [Html5QrcodeSupportedFormats.QR_CODE] })
  try {
    return await decoder.scanFile(file, false)
  } finally {
    try { decoder.clear() } catch { /* nothing rendered */ }
  }
}

export async function qrDataUrl(text, width = 360) {
  const { default: QRCode } = await import('qrcode')
  return QRCode.toDataURL(text, { errorCorrectionLevel: 'M', margin: 2, width, color: { dark: '#102a52', light: '#ffffff' } })
}
