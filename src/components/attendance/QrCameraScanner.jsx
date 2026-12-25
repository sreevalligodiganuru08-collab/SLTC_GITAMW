import { useEffect, useId, useRef, useState } from 'react'
import { CameraOff } from 'lucide-react'
import '../../attendance.css'

function describeCameraError(error) {
  const name = error?.name || ''
  const text = String(error?.message || error || '')
  if (name === 'NotAllowedError' || /permission|denied|not allowed/i.test(text)) {
    return 'Camera permission was denied. Allow camera access in the browser settings, or use Upload QR Image.'
  }
  if (name === 'NotFoundError' || /not ?found|no camera|requested device/i.test(text)) {
    return 'No camera was found on this device. Use Upload QR Image or mark attendance manually.'
  }
  if (name === 'NotReadableError' || /in use|could not start|not readable/i.test(text)) {
    return 'The camera is being used by another app or tab. Close it and try again.'
  }
  return 'The camera could not be started. Use Upload QR Image or mark attendance manually.'
}

export function cameraUnavailableReason() {
  if (typeof window === 'undefined') return ''
  if (!window.isSecureContext) {
    return 'Camera scanning needs a secure (HTTPS) connection or localhost. Use Upload QR Image instead.'
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    return 'This browser does not support camera access. Use Upload QR Image instead.'
  }
  return ''
}

// Mounting this component turns the camera on; unmounting always turns it off.
// The parent renders at most one scanner, so only one camera session can exist.
export default function QrCameraScanner({ onDecode, hint = 'Hold the QR code inside the frame.' }) {
  const regionId = `sltc-qr-region-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  const onDecodeRef = useRef(onDecode)
  const [state, setState] = useState('starting')
  const [error, setError] = useState('')

  useEffect(() => {
    onDecodeRef.current = onDecode
  }, [onDecode])

  useEffect(() => {
    const unavailable = cameraUnavailableReason()
    if (unavailable) {
      setError(unavailable)
      setState('error')
      return undefined
    }
    let cancelled = false
    let scanner = null
    let started = false

    async function stopScanner() {
      if (!scanner || !started) return
      started = false
      try {
        await scanner.stop()
        scanner.clear()
      } catch {
        // The camera is already stopped.
      }
    }

    ;(async () => {
      try {
        const { Html5Qrcode, Html5QrcodeSupportedFormats } = await import('html5-qrcode')
        if (cancelled) return
        scanner = new Html5Qrcode(regionId, {
          verbose: false,
          formatsToSupport: [Html5QrcodeSupportedFormats.QR_CODE],
        })
        await scanner.start(
          { facingMode: 'environment' },
          {
            fps: 10,
            qrbox: (width, height) => {
              const size = Math.max(160, Math.floor(Math.min(width, height) * 0.7))
              return { width: size, height: size }
            },
          },
          (text) => onDecodeRef.current?.(text),
          () => {},
        )
        started = true
        if (cancelled) {
          await stopScanner()
          return
        }
        setState('scanning')
      } catch (startError) {
        if (!cancelled) {
          setError(describeCameraError(startError))
          setState('error')
        }
      }
    })()

    return () => {
      cancelled = true
      stopScanner()
    }
  }, [regionId])

  return (
    <div className="attendance-scanner">
      <div id={regionId} className="attendance-scanner-region" />
      {state === 'starting' && <p className="attendance-scanner-hint">Starting camera… allow camera access if your browser asks.</p>}
      {state === 'scanning' && <p className="attendance-scanner-hint">{hint}</p>}
      {state === 'error' && <p className="attendance-scanner-error" role="alert"><CameraOff size={16} /> {error}</p>}
    </div>
  )
}
