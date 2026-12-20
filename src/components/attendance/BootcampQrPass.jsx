import { useEffect, useState } from 'react'
import { Download, Printer, QrCode, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import '../../attendance.css'

function formatDate(value, withTime = false) {
  if (!value) return ''
  const date = new Date(value.length === 10 ? `${value}T00:00:00` : value)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat(undefined, withTime ? { dateStyle: 'medium', timeStyle: 'short' } : { dateStyle: 'medium' }).format(date)
}

function fileSafe(text) {
  return String(text || 'bootcamp').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60)
}

export default function BootcampQrPass({ registrationId, onClose }) {
  const [pass, setPass] = useState(null)
  const [image, setImage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    setPass(null)
    setImage('')
    setError('')
    portalApi(`/api/bootcamp-registrations/${registrationId}/attendance-pass/`)
      .then(async (data) => {
        if (cancelled) return
        setPass(data)
        if (!data.available || !data.qr_payload) return
        const { default: QRCode } = await import('qrcode')
        const url = await QRCode.toDataURL(data.qr_payload, {
          errorCorrectionLevel: 'M',
          margin: 2,
          width: 320,
          color: { dark: '#102a52', light: '#ffffff' },
        })
        if (!cancelled) setImage(url)
      })
      .catch((loadError) => {
        if (!cancelled) setError(loadError.message || 'Your QR pass could not be loaded.')
      })
    return () => {
      cancelled = true
    }
  }, [registrationId])

  useEffect(() => {
    const onKey = (event) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.classList.remove('printing-qr-pass')
    }
  }, [onClose])

  function printPass() {
    const finish = () => {
      document.body.classList.remove('printing-qr-pass')
      window.removeEventListener('afterprint', finish)
    }
    document.body.classList.add('printing-qr-pass')
    window.addEventListener('afterprint', finish)
    window.print()
  }

  return (
    <div className="bootcamp-modal-backdrop" role="presentation" onMouseDown={onClose}>
      <div className="bootcamp-modal qr-pass-modal" role="dialog" aria-modal="true" aria-label="Attendance QR pass" onMouseDown={(event) => event.stopPropagation()}>
        <div className="bootcamp-modal-heading">
          <div><span className="bootcamp-eyebrow">MY QR PASS</span><h2>{pass?.bootcamp?.title || 'Attendance pass'}</h2></div>
          <button type="button" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>

        {error && <div className="bootcamp-alert error" role="alert"><span>{error}</span></div>}
        {!pass && !error && <p className="attendance-muted">Loading your pass…</p>}

        {pass && (
          <>
            <article className="qr-pass-card">
              <span className="qr-pass-brand">SLTC BOOTCAMP ATTENDANCE PASS</span>
              <h3>{pass.bootcamp.title}</h3>
              <div className="qr-pass-code">
                {pass.available
                  ? (image ? <img src={image} alt={`Attendance QR code for ${pass.participant_name}`} /> : <span className="attendance-muted">Preparing QR code…</span>)
                  : <div className="qr-pass-unavailable"><QrCode size={42} /><p>{pass.reason}</p></div>}
              </div>
              <dl>
                <div><dt>Participant</dt><dd>{pass.participant_name}</dd></div>
                <div><dt>Registration</dt><dd><span className={`bootcamp-status ${pass.registration_status}`}>{pass.registration_status}</span></dd></div>
                {pass.bootcamp.starts_at && <div><dt>Date</dt><dd>{formatDate(pass.bootcamp.starts_at)}</dd></div>}
                {pass.bootcamp.venue_or_mode && <div><dt>Venue</dt><dd>{pass.bootcamp.venue_or_mode}</dd></div>}
              </dl>
              {pass.available && <p className="qr-pass-instruction">Show this QR code to the bootcamp coordinator for attendance.</p>}
            </article>

            {pass.available && image && (
              <div className="bootcamp-form-actions">
                <a className="bootcamp-secondary qr-pass-action" href={image} download={`sltc-qr-pass-${fileSafe(pass.bootcamp.title)}.png`}><Download size={15} /> Download QR</a>
                <button type="button" className="bootcamp-primary qr-pass-action" onClick={printPass}><Printer size={15} /> Print pass</button>
              </div>
            )}

            {pass.history?.length > 0 && (
              <section className="qr-pass-history">
                <h4>My attendance</h4>
                <ul>
                  {pass.history.map((row, index) => (
                    <li key={`${index}-${row.session}`}>
                      <span>{row.session} · {formatDate(row.session_date)}</span>
                      <span className={`attendance-state ${row.status}`}>{row.status}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  )
}
