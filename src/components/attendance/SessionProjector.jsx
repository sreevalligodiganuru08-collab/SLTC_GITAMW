import { useEffect, useRef, useState } from 'react'
import { Pause, Play, RefreshCw, Square, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { formatCountdown, formatJoinCode, joinUrl, qrDataUrl, remainingMs } from '../../lib/attendanceQr.js'
import { dateTime } from './format.js'

const REFRESH_MS = 5000

// Full-screen session QR for a projector: the QR, the typed code, a countdown and live
// counts. The QR holds only a join link with the session code; joining still needs a
// signed-in student with an approved registration.
export default function SessionProjector({ sessionId, onClose, onChanged }) {
  const [session, setSession] = useState(null)
  const [image, setImage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [, setTick] = useState(0)
  const receivedAt = useRef(Date.now())

  async function load() {
    try {
      const data = await portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/`)
      receivedAt.current = Date.now()
      setSession(data)
      setError('')
    } catch (loadError) {
      setError(loadError.message || 'The session could not be loaded.')
    }
  }

  useEffect(() => {
    load()
    const poll = setInterval(() => { if (!document.hidden) load() }, REFRESH_MS)
    const clock = setInterval(() => setTick((value) => value + 1), 1000)
    const onKey = (event) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => { clearInterval(poll); clearInterval(clock); window.removeEventListener('keydown', onKey) }
  }, [sessionId]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let cancelled = false
    if (!session?.join_code) { setImage(''); return undefined }
    qrDataUrl(joinUrl(window.location.origin, session.join_code), 640).then((url) => { if (!cancelled) setImage(url) })
    return () => { cancelled = true }
  }, [session?.join_code])

  async function act(request) {
    setBusy(true)
    try {
      const data = await request()
      receivedAt.current = Date.now()
      setSession(data)
      onChanged?.()
      setError('')
    } catch (actionError) {
      setError(actionError.message || 'The session could not be updated.')
    } finally {
      setBusy(false)
    }
  }

  const patch = (body) => act(() => portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/`, { method: 'PATCH', body: JSON.stringify(body) }))
  const newCode = () => act(() => portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/new-code/`, { method: 'POST', body: JSON.stringify({}) }))

  const left = session ? remainingMs(session.join_expires_at, session.server_time, receivedAt.current) : null
  const expired = left !== null && left <= 0
  const accepting = session && session.status === 'open' && session.join_active && !expired
  let statusText = 'Scan to join this session'
  if (session?.status === 'closed') statusText = 'This session is closed'
  else if (session && !session.join_active) statusText = 'Joining is paused'
  else if (expired) statusText = 'This QR has expired'

  return (
    <div className="ep-projector" role="dialog" aria-modal="true" aria-label="Session QR">
      <div className="ep-projector-head">
        <div><span>SLTC BOOTCAMP ATTENDANCE · {session?.bootcamp_title}</span><h2>{session?.title || 'Loading session…'}</h2></div>
        <div className="ep-actions">
          {session?.status === 'open' && <button type="button" className="portal-secondary-button" disabled={busy} onClick={newCode}><RefreshCw size={15} /> New QR</button>}
          {session?.status === 'open' && (session.join_active
            ? <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => patch({ join_active: false })}><Pause size={15} /> Pause joining</button>
            : <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => patch({ join_active: true })}><Play size={15} /> Resume joining</button>)}
          {session?.status === 'open'
            ? <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => { if (window.confirm('Close this session? Students can no longer join or verify passes.')) patch({ status: 'closed' }) }}><Square size={15} /> Close session</button>
            : session && <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => patch({ status: 'open' })}><Play size={15} /> Reopen</button>}
          <button type="button" className="ep-icon-button" onClick={onClose} aria-label="Exit projection"><X size={17} /></button>
        </div>
      </div>

      <div className="ep-projector-body">
        {accepting && image ? (
          <div className="ep-projector-qr"><img src={image} alt="Session join QR code" /></div>
        ) : (
          <div className="ep-projector-inactive">{session ? statusText : 'Loading…'}</div>
        )}
        <div className="ep-projector-info">
          <p>{statusText}{accepting ? ' — or enter the code at SLTC Portal → Bootcamps → Attendance' : ''}</p>
          {session?.join_code && <div className="ep-projector-code" aria-label="Session code">{formatJoinCode(session.join_code)}</div>}
          {accepting && <div className="ep-projector-countdown" aria-live="off">Expires in {formatCountdown(left)}</div>}
          {session && <p>{session.starts_at ? `${dateTime(session.starts_at)}` : ''}{session.ends_at ? ` – ${dateTime(session.ends_at)}` : ''}</p>}
          {session?.quiz?.required && <p>After joining, students take a {session.quiz.duration_minutes}-minute quiz (pass mark {session.quiz.pass_mark}%) to receive their personal pass.</p>}
          {session?.summary && (
            <div className="ep-projector-stats">
              <div><strong>{session.summary.joined}</strong>Joined</div>
              {session.quiz?.required && <div><strong>{session.summary.quiz_passed}</strong>Quiz passed</div>}
              <div><strong>{session.summary.present}</strong>Verified present</div>
              <div><strong>{session.summary.total_registered}</strong>Registered</div>
            </div>
          )}
          {error && <p role="alert" style={{ color: '#f6b8b2' }}>{error}</p>}
        </div>
      </div>
      <p style={{ margin: 0, opacity: 0.6, fontSize: 13 }}>Press Esc to exit. The QR stops working when it expires, joining is paused or the session closes.</p>
    </div>
  )
}
