import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { Camera, CameraOff, CheckCircle2, Download, ImageUp, LogIn, QrCode, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { decodeQrImage, describeScanResult, formatCountdown, isPassPayload, joinCodeFrom, qrDataUrl, remainingMs, validateQrImage } from '../../lib/attendanceQr.js'
import QrCameraScanner from './QrCameraScanner.jsx'
import QuizRunner from './QuizRunner.jsx'
import { PASS_LABELS, dateTime, day } from './format.js'
import '../../eventPortal.css'
import StatusBadge from '../StatusBadge.jsx'

function fileSafe(text) {
  return String(text || 'session').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60)
}

function stateLabel(state) {
  if (state.attendance?.status === 'present') return ['present', 'Attendance verified']
  if (state.attendance?.status === 'absent') return ['absent', 'Marked absent']
  return [state.pass?.status || 'not_joined', PASS_LABELS[state.pass?.status] || 'Joined']
}

// One session from the student's side: quiz, personal pass, and verification.
function SessionDetail({ initial, onClose, onChanged }) {
  const decoderId = `sltc-pass-decoder-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  const [state, setState] = useState(initial)
  const [image, setImage] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)
  const [quizResult, setQuizResult] = useState(null)
  const [, setTick] = useState(0)
  const receivedAt = useRef(Date.now())
  // Bumped whenever an action replaces the state, so a poll that started earlier
  // cannot overwrite a newer result (for example a just-verified pass).
  const version = useRef(0)
  const sessionId = state.session.id

  const refresh = useCallback(async () => {
    const started = version.current
    try {
      const next = await portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/me/`)
      if (started !== version.current) return
      version.current += 1
      receivedAt.current = Date.now()
      setState(next)
    } catch {
      // The next refresh retries.
    }
  }, [sessionId])

  // While the pass waits to be scanned, notice when the lead verifies it.
  useEffect(() => {
    if (state.pass?.status !== 'ready') return undefined
    const poll = setInterval(() => { if (!document.hidden) refresh() }, 5000)
    const clock = setInterval(() => setTick((value) => value + 1), 1000)
    return () => { clearInterval(poll); clearInterval(clock) }
  }, [state.pass?.status, refresh])

  useEffect(() => {
    let cancelled = false
    const payload = state.pass?.qr_payload
    if (!payload) { setImage(''); return undefined }
    qrDataUrl(payload, 360).then((url) => { if (!cancelled) setImage(url) })
    return () => { cancelled = true }
  }, [state.pass?.qr_payload])

  useEffect(() => { if (state.attendance?.status === 'present') onChanged?.() }, [state.attendance?.status]) // eslint-disable-line react-hooks/exhaustive-deps

  async function startQuiz() {
    setBusy(true)
    setMessage(null)
    try {
      const next = await portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/quiz/start/`, { method: 'POST', body: JSON.stringify({}) })
      version.current += 1
      receivedAt.current = Date.now()
      setState(next)
      setQuizResult(null)
    } catch (startError) {
      setMessage({ tone: 'error', title: 'The quiz could not start', detail: startError.message })
    } finally {
      setBusy(false)
    }
  }

  async function uploadPass(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    const problem = await validateQrImage(file)
    if (problem) return setMessage({ tone: 'error', title: 'Choose another image', detail: problem })
    setBusy(true)
    setMessage(null)
    try {
      let decoded = ''
      try {
        decoded = await decodeQrImage(file, decoderId)
      } catch {
        setMessage({ tone: 'error', title: 'No QR code found', detail: 'Upload the pass image you downloaded, or a sharp screenshot of it.' })
        return
      }
      if (!isPassPayload(decoded)) {
        setMessage({ tone: 'error', title: 'Not an attendance pass', detail: 'This QR code is not an SLTC personal attendance pass.' })
        return
      }
      try {
        const body = await portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/verify-my-pass/`, { method: 'POST', body: JSON.stringify({ credential: decoded }) })
        setMessage(describeScanResult(body))
        if (body.state) { version.current += 1; setState(body.state) }
      } catch (verifyError) {
        setMessage(describeScanResult(verifyError.data, verifyError.message))
        if (verifyError.data?.state) { version.current += 1; setState(verifyError.data.state) }
      }
    } finally {
      setBusy(false)
    }
  }

  const { session, pass, quiz, attendance } = state
  const active = quiz.active_attempt
  const verified = attendance?.status === 'present'
  const left = pass?.expires_at ? remainingMs(pass.expires_at, session.server_time, receivedAt.current) : null

  return (
    <div className="ep-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !active) onClose() }}>
      <section className="ep-modal" role="dialog" aria-modal="true" aria-label="Attendance session">
        <div className="ep-modal-head">
          <div>
            <span className="portal-kicker">{session.bootcamp_title}</span>
            <h2>{session.title}</h2>
            <p className="ep-small">{day(session.session_date)}{session.starts_at ? ` · ${dateTime(session.starts_at)}` : ''}</p>
          </div>
          {!active && <button type="button" className="ep-icon-button" onClick={onClose} aria-label="Close"><X size={17} /></button>}
        </div>

        {message && <div className={`ep-scan-result ${message.tone}`} role="status"><strong>{message.title}</strong>{message.detail && <span>{message.detail}</span>}</div>}

        {verified ? (
          <div className="ep-thanks">
            <CheckCircle2 size={36} />
            <h3>Attendance verified</h3>
            <p className="ep-muted">{attendance.method_label} · {dateTime(attendance.marked_at)}</p>
          </div>
        ) : active ? (
          <QuizRunner sessionId={session.id} attempt={active} onFinished={(body) => { version.current += 1; setState(body); setQuizResult(body.result); receivedAt.current = Date.now() }} />
        ) : (
          <>
            {quizResult && (
              <div className={`ep-scan-result ${quizResult.passed ? 'success' : 'error'}`} role="status">
                <strong>{quizResult.late ? 'Time ran out' : quizResult.passed ? 'Quiz passed' : 'Quiz not passed'}</strong>
                <span>Score {quizResult.score}/{quizResult.total} ({quizResult.percentage}%) · pass mark {quizResult.pass_mark}%</span>
              </div>
            )}
            {pass?.status === 'awaiting_quiz' && (
              <div className="ep-question">
                <strong style={{ color: '#102a52' }}>Complete the session quiz to receive your pass</strong>
                <span className="ep-small">{session.quiz.total_questions ? `${session.quiz.question_count || session.quiz.total_questions} questions · ${session.quiz.duration_minutes} minutes · pass mark ${session.quiz.pass_mark}% · attempt ${Math.min(quiz.attempts_used + 1, session.quiz.max_attempts)} of ${session.quiz.max_attempts}` : 'The lead is still preparing the quiz.'}</span>
                {quiz.can_start
                  ? <button type="button" className="portal-primary-button" style={{ width: 'fit-content' }} disabled={busy} onClick={startQuiz}>Start quiz</button>
                  : <span className="ep-small">{!session.quiz.open ? 'The quiz is not open yet. Keep this window open or come back shortly.' : quiz.attempts_used >= session.quiz.max_attempts ? 'You have used all your attempts. Ask the lead for help.' : ''}</span>}
                {!quiz.can_start && !session.quiz.open && <button type="button" className="portal-secondary-button" style={{ width: 'fit-content' }} onClick={refresh}>Check again</button>}
              </div>
            )}
            {pass?.status === 'ready' && (
              <div className="ep-pass">
                <span className="portal-kicker">PERSONAL ATTENDANCE PASS · SINGLE USE</span>
                {pass.qr_payload ? (image ? <img src={image} alt="Your personal attendance pass" /> : <p className="ep-muted">Preparing your pass…</p>) : <p className="ep-muted">This pass has expired. Ask the lead to mark you manually.</p>}
                <strong style={{ color: '#102a52' }}>{state.participant_name}</strong>
                {left !== null && pass.qr_payload && <span className="ep-small">Valid for {formatCountdown(left)} · show it to the lead to be marked present</span>}
                <div className="ep-actions" style={{ justifyContent: 'center' }}>
                  {image && <a className="portal-secondary-button" href={image} download={`sltc-pass-${fileSafe(session.bootcamp_title)}-${fileSafe(session.title)}.png`}><Download size={15} /> Download pass</a>}
                  {session.allow_student_upload && pass.qr_payload && (
                    <label className="portal-primary-button" style={{ position: 'relative', overflow: 'hidden', cursor: busy ? 'wait' : 'pointer' }}>
                      <ImageUp size={15} /> {busy ? 'Verifying…' : 'Upload pass to verify'}
                      <input type="file" accept="image/png,image/jpeg,image/webp" disabled={busy} onChange={uploadPass} style={{ position: 'absolute', inset: 0, opacity: 0, cursor: 'pointer' }} />
                    </label>
                  )}
                </div>
                <div id={decoderId} className="attendance-hidden-decoder" />
              </div>
            )}
            {pass?.status === 'ready' && !session.quiz.required && quiz.can_start && (
              <button type="button" className="portal-secondary-button" style={{ width: 'fit-content' }} disabled={busy} onClick={startQuiz}>Take the optional session quiz</button>
            )}
            {pass?.status === 'revoked' && <div className="ep-alert error"><span>Your pass for this session was revoked. Contact the lead.</span></div>}
            {attendance?.status === 'absent' && <div className="ep-alert warning"><span>The lead marked you absent for this session{attendance.reason ? `: ${attendance.reason}` : ''}.</span></div>}
          </>
        )}
      </section>
    </div>
  )
}

// Join attendance sessions (scan, link or code) and see your sessions and passes.
export default function StudentAttendance({ pendingJoinCode, onJoinCodeUsed }) {
  const [sessions, setSessions] = useState(null)
  const [code, setCode] = useState('')
  const [scanning, setScanning] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)
  const [open, setOpen] = useState(null)
  const joining = useRef(false)

  const load = useCallback(async () => {
    try {
      setSessions(await portalApi('/api/bootcamp-attendance/my-sessions/'))
    } catch (loadError) {
      setMessage({ tone: 'error', title: 'Could not load your sessions', detail: loadError.message })
    }
  }, [])
  useEffect(() => { load() }, [load])

  const join = useCallback(async (rawCode, method) => {
    const clean = joinCodeFrom(rawCode)
    if (!clean) {
      setMessage({ tone: 'error', title: 'That is not a session code', detail: 'Session codes have 8 letters and numbers, like ABCD-2345.' })
      return
    }
    if (joining.current) return
    joining.current = true
    setBusy(true)
    setMessage(null)
    try {
      const state = await portalApi('/api/bootcamp-attendance/join/', { method: 'POST', body: JSON.stringify({ code: clean, method }) })
      setCode('')
      setScanning(false)
      setMessage({ tone: 'success', title: state.result === 'already_joined' ? 'You already joined this session' : 'You joined the session', detail: state.session.title })
      setOpen(state)
      load()
    } catch (joinError) {
      setMessage({ tone: 'error', title: 'Could not join', detail: joinError.message })
    } finally {
      joining.current = false
      setBusy(false)
    }
  }, [load])

  useEffect(() => {
    if (!pendingJoinCode) return
    onJoinCodeUsed?.()
    join(pendingJoinCode, 'link')
  }, [pendingJoinCode]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="ep-stack">
      <section className="ep-section">
        <div className="ep-head">
          <div><span className="portal-kicker">JOIN A SESSION</span><h3>Mark your attendance</h3><p className="ep-small">Scan the QR the lead is showing, or type the session code under it.</p></div>
        </div>
        <form className="ep-actions" onSubmit={(event) => { event.preventDefault(); join(code, 'code') }}>
          <div className="ep-field" style={{ flex: '1 1 220px' }}><input value={code} onChange={(event) => setCode(event.target.value)} placeholder="Session code, e.g. ABCD-2345" aria-label="Session code" autoCapitalize="characters" autoComplete="off" /></div>
          <button type="submit" className="portal-primary-button" disabled={busy || !code.trim()}><LogIn size={15} /> {busy ? 'Joining…' : 'Join'}</button>
          {scanning
            ? <button type="button" className="portal-secondary-button" onClick={() => setScanning(false)}><CameraOff size={15} /> Stop camera</button>
            : <button type="button" className="portal-secondary-button" onClick={() => setScanning(true)}><Camera size={15} /> Scan session QR</button>}
        </form>
        {scanning && <QrCameraScanner hint="Point your camera at the session QR on the screen." onDecode={(text) => { if (joinCodeFrom(text)) join(text, 'scan') }} />}
        {message && <div className={`ep-scan-result ${message.tone}`} role="status"><strong>{message.title}</strong>{message.detail && <span>{message.detail}</span>}</div>}
      </section>

      <section className="ep-section">
        <div className="ep-head"><div><span className="portal-kicker">MY SESSIONS</span><h3>Attendance history</h3></div></div>
        {!sessions && <p className="ep-muted">Loading…</p>}
        {sessions && !sessions.length && <div className="portal-empty"><QrCode size={22} /><strong>No sessions yet</strong><p>Sessions you join appear here with your pass and attendance.</p></div>}
        {sessions?.map((state) => {
          const [tone, label] = stateLabel(state)
          return (
            <article className="ep-session-row" key={state.session.id}>
              <div>
                <strong style={{ color: '#102a52' }}>{state.session.title}</strong>
                <span className="ep-small">{state.session.bootcamp_title} · {day(state.session.session_date)}</span>
              </div>
              <div className="ep-actions">
                <StatusBadge className="ep-badge" status={tone} label={label} />
                <button type="button" className={state.pass?.status === 'ready' || state.pass?.status === 'awaiting_quiz' ? 'portal-primary-button' : 'portal-secondary-button'} onClick={() => setOpen(state)}>
                  {state.pass?.status === 'ready' ? 'Show my pass' : state.pass?.status === 'awaiting_quiz' ? 'Take quiz' : 'Details'}
                </button>
              </div>
            </article>
          )
        })}
      </section>

      {open && <SessionDetail key={open.session.id} initial={open} onClose={() => { setOpen(null); load() }} onChanged={load} />}
    </div>
  )
}
