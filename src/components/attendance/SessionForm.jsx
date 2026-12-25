import { useState } from 'react'
import { X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { combine, fromLocalInput, hhmm, toLocalInput, todayValue } from './format.js'

function initialValues(session) {
  if (!session) {
    return {
      title: '', session_date: todayValue(), start_time: '', end_time: '', description: '',
      qr_validity_minutes: 15, counts_for_certificate: true, allow_student_upload: true,
      quiz_required: false, quiz_duration_minutes: 10, quiz_question_count: 0, quiz_pass_mark: 60,
      quiz_max_attempts: 1, quiz_opens_at: '', quiz_closes_at: '',
    }
  }
  return {
    title: session.title, session_date: session.session_date, description: session.description || '',
    start_time: hhmm(session.starts_at), end_time: hhmm(session.ends_at),
    qr_validity_minutes: session.qr_validity_minutes, counts_for_certificate: session.counts_for_certificate,
    allow_student_upload: session.allow_student_upload, quiz_required: session.quiz.required,
    quiz_duration_minutes: session.quiz.duration_minutes, quiz_question_count: session.quiz.question_count,
    quiz_pass_mark: session.quiz.pass_mark, quiz_max_attempts: session.quiz.max_attempts,
    quiz_opens_at: toLocalInput(session.quiz.opens_at), quiz_closes_at: toLocalInput(session.quiz.closes_at),
  }
}

// Create a session (which generates its session QR) or edit an existing one's settings.
export default function SessionForm({ bootcampId, session, onClose, onSaved }) {
  const [values, setValues] = useState(() => initialValues(session))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const set = (key, value) => setValues((current) => ({ ...current, [key]: value }))

  async function submit(event) {
    event.preventDefault()
    if (!values.title.trim()) return setError('Give the session a title.')
    const startsAt = combine(values.session_date, values.start_time)
    const endsAt = combine(values.session_date, values.end_time)
    if (startsAt && endsAt && new Date(endsAt) <= new Date(startsAt)) return setError('The session must end after it starts.')
    const payload = {
      title: values.title.trim(), session_date: values.session_date, description: values.description.trim(),
      starts_at: startsAt, ends_at: endsAt,
      qr_validity_minutes: Number(values.qr_validity_minutes) || 15,
      counts_for_certificate: values.counts_for_certificate, allow_student_upload: values.allow_student_upload,
      quiz_duration_minutes: Number(values.quiz_duration_minutes) || 10,
      quiz_question_count: Number(values.quiz_question_count) || 0,
      quiz_pass_mark: Number(values.quiz_pass_mark),
      quiz_max_attempts: Number(values.quiz_max_attempts) || 1,
      quiz_opens_at: fromLocalInput(values.quiz_opens_at), quiz_closes_at: fromLocalInput(values.quiz_closes_at),
    }
    if (!session || values.quiz_required !== session.quiz.required) payload.quiz_required = values.quiz_required
    setBusy(true)
    setError('')
    try {
      const saved = await portalApi(session ? `/api/bootcamp-attendance-sessions/${session.id}/` : `/api/bootcamps/${bootcampId}/attendance-sessions/`, {
        method: session ? 'PATCH' : 'POST',
        body: JSON.stringify(payload),
      })
      onSaved(saved)
    } catch (saveError) {
      setError(saveError.message || 'The session could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="ep-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}>
      <form className="ep-modal" role="dialog" aria-modal="true" aria-label={session ? 'Edit session' : 'New session'} onSubmit={submit} noValidate>
        <div className="ep-modal-head">
          <div><span className="portal-kicker">ATTENDANCE SESSION</span><h2>{session ? 'Edit session' : 'Generate new session QR'}</h2></div>
          <button type="button" className="ep-icon-button" onClick={onClose} aria-label="Close"><X size={17} /></button>
        </div>
        <label className="ep-field">Session title<input value={values.title} maxLength={120} placeholder="Day 1 — Foundations" onChange={(event) => set('title', event.target.value)} /></label>
        <div className="ep-grid-3">
          <label className="ep-field">Date<input type="date" value={values.session_date} onChange={(event) => set('session_date', event.target.value)} /></label>
          <label className="ep-field">Starts<input type="time" value={values.start_time} onChange={(event) => set('start_time', event.target.value)} /></label>
          <label className="ep-field">Ends<input type="time" value={values.end_time} onChange={(event) => set('end_time', event.target.value)} /><small>Personal passes expire at the end time.</small></label>
        </div>
        <div className="ep-grid-2">
          <label className="ep-field">Session QR valid for (minutes)<input type="number" min={1} max={720} value={values.qr_validity_minutes} onChange={(event) => set('qr_validity_minutes', event.target.value)} /><small>Counted from the start time, or from now if the session has started.</small></label>
          <label className="ep-field">Notes for students<input value={values.description} maxLength={500} onChange={(event) => set('description', event.target.value)} /></label>
        </div>
        <label className="ep-check"><input type="checkbox" checked={values.counts_for_certificate} onChange={(event) => set('counts_for_certificate', event.target.checked)} /> Counts toward the bootcamp certificate</label>
        <label className="ep-check"><input type="checkbox" checked={values.allow_student_upload} onChange={(event) => set('allow_student_upload', event.target.checked)} /> Students may verify by uploading their own pass</label>

        <fieldset className="ep-question">
          <legend>Session quiz</legend>
          <label className="ep-check"><input type="checkbox" checked={values.quiz_required} onChange={(event) => set('quiz_required', event.target.checked)} /> Mandatory: issue the personal pass only after the student passes the quiz</label>
          <div className="ep-grid-2">
            <label className="ep-field">Time limit (minutes)<input type="number" min={1} max={180} value={values.quiz_duration_minutes} onChange={(event) => set('quiz_duration_minutes', event.target.value)} /></label>
            <label className="ep-field">Questions per student<input type="number" min={0} max={50} value={values.quiz_question_count} onChange={(event) => set('quiz_question_count', event.target.value)} /><small>0 asks every question; fewer picks a random set.</small></label>
            <label className="ep-field">Pass mark (%)<input type="number" min={0} max={100} value={values.quiz_pass_mark} onChange={(event) => set('quiz_pass_mark', event.target.value)} /></label>
            <label className="ep-field">Attempts allowed<input type="number" min={1} max={5} value={values.quiz_max_attempts} onChange={(event) => set('quiz_max_attempts', event.target.value)} /></label>
            <label className="ep-field">Quiz opens (optional)<input type="datetime-local" value={values.quiz_opens_at} onChange={(event) => set('quiz_opens_at', event.target.value)} /></label>
            <label className="ep-field">Quiz closes (optional)<input type="datetime-local" value={values.quiz_closes_at} onChange={(event) => set('quiz_closes_at', event.target.value)} /></label>
          </div>
          <p className="ep-small">Add questions and publish the quiz from the session&apos;s Quiz button.</p>
        </fieldset>

        {error && <div className="ep-alert error" role="alert"><span>{error}</span></div>}
        <div className="ep-actions" style={{ justifyContent: 'flex-end' }}>
          <button type="button" className="portal-secondary-button" disabled={busy} onClick={onClose}>Cancel</button>
          <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Saving…' : session ? 'Save changes' : 'Create session & QR'}</button>
        </div>
      </form>
    </div>
  )
}
