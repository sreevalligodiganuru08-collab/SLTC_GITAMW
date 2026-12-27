import { useCallback, useEffect, useState } from 'react'
import { ClipboardCheck, ListChecks, MonitorPlay, Pencil, Plus, QrCode } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { formatJoinCode } from '../../lib/attendanceQr.js'
import QuizEditor from './QuizEditor.jsx'
import SessionForm from './SessionForm.jsx'
import SessionProjector from './SessionProjector.jsx'
import VerifyPanel from './VerifyPanel.jsx'
import { day, timeOnly } from './format.js'
import StatusBadge from '../StatusBadge.jsx'

// The lead's attendance sessions for one bootcamp. `focus` limits the buttons shown:
// 'attendance' (session QR and verification) or 'quizzes' (session quizzes).
export default function SessionManager({ bootcampId, focus = 'attendance', onChanged }) {
  const [sessions, setSessions] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [open, setOpen] = useState(null)

  const load = useCallback(async () => {
    try {
      setSessions(await portalApi(`/api/bootcamps/${bootcampId}/attendance-sessions/`))
      setError('')
    } catch (loadError) {
      setError(loadError.message || 'Sessions could not be loaded.')
    }
  }, [bootcampId])
  useEffect(() => { load() }, [load])

  const changed = () => { load(); onChanged?.() }

  return (
    <section className="ep-section">
      <div className="ep-head">
        <div>
          <span className="portal-kicker">{focus === 'quizzes' ? 'CLASSROOM QUIZZES' : 'SESSIONS & QR'}</span>
          <h3>{focus === 'quizzes' ? 'Session quizzes' : 'Attendance sessions'}</h3>
          <p className="ep-small">{focus === 'quizzes'
            ? 'Each session can have a timed quiz. A mandatory quiz must be passed before the student receives their personal pass.'
            : 'Project the session QR; students join, complete the quiz if required, and present their personal pass for verification.'}</p>
        </div>
        <button type="button" className="portal-primary-button" onClick={() => setOpen({ kind: 'form' })}><Plus size={15} /> Generate new session QR</button>
      </div>
      {(error || notice) && <div className={`ep-alert ${error ? 'error' : 'success'}`} role="status"><span>{error || notice}</span></div>}
      {!sessions && !error && <p className="ep-muted">Loading sessions…</p>}
      {sessions && !sessions.length && <div className="portal-empty"><QrCode size={22} /><strong>No sessions yet</strong><p>Create the first session to generate its QR code and join code.</p></div>}
      {sessions?.map((session) => (
        <article className="ep-session-row" key={session.id}>
          <div>
            <strong style={{ color: '#102a52' }}>{session.title}</strong>
            <span className="ep-small">{day(session.session_date)}{session.starts_at ? ` · ${timeOnly(session.starts_at)}` : ''}{session.ends_at ? `–${timeOnly(session.ends_at)}` : ''} · Code {formatJoinCode(session.join_code)}</span>
            <span className="ep-small">
              {session.summary.present}/{session.summary.total_registered} verified · {session.summary.joined} joined
              {session.quiz.total_questions ? ` · Quiz: ${session.quiz.total_questions} question${session.quiz.total_questions === 1 ? '' : 's'}, ${session.summary.quiz_passed} passed` : ' · No quiz'}
              {session.counts_for_certificate ? ' · Counts for certificate' : ''}
            </span>
          </div>
          <div className="ep-actions">
            <StatusBadge className="ep-badge" status={session.status} label={session.status === 'open' ? (session.accepting_joins ? 'Accepting joins' : 'Open') : 'Closed'} />
            {session.quiz.required && <StatusBadge className="ep-badge" status={session.quiz.status} label={`Quiz ${session.quiz.status}`} />}
            {focus === 'attendance' && <button type="button" className="portal-secondary-button" onClick={() => setOpen({ kind: 'projector', id: session.id })}><MonitorPlay size={15} /> Show QR</button>}
            {focus === 'attendance' && <button type="button" className="portal-secondary-button" onClick={() => setOpen({ kind: 'verify', id: session.id })}><ClipboardCheck size={15} /> Verify &amp; records</button>}
            <button type="button" className={focus === 'quizzes' ? 'portal-primary-button' : 'portal-secondary-button'} onClick={() => setOpen({ kind: 'quiz', id: session.id })}><ListChecks size={15} /> Quiz</button>
            <button type="button" className="portal-small-button" onClick={() => setOpen({ kind: 'form', session })}><Pencil size={13} /> Settings</button>
          </div>
        </article>
      ))}

      {open?.kind === 'form' && (
        <SessionForm bootcampId={bootcampId} session={open.session} onClose={() => setOpen(null)} onSaved={(saved) => {
          setOpen(open.session ? null : { kind: 'projector', id: saved.id })
          setNotice(open.session ? 'Session updated.' : 'Session created. Its QR is now showing.')
          changed()
        }} />
      )}
      {open?.kind === 'projector' && <SessionProjector sessionId={open.id} onClose={() => { setOpen(null); changed() }} onChanged={load} />}
      {open?.kind === 'verify' && <VerifyPanel sessionId={open.id} onClose={() => { setOpen(null); changed() }} onChanged={load} />}
      {open?.kind === 'quiz' && <QuizEditor sessionId={open.id} onClose={() => { setOpen(null); changed() }} onChanged={load} />}
    </section>
  )
}
