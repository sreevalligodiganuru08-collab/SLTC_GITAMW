import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, ClipboardList, Star, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { draftFromAnswers, formatAnswer, missingRequired, questionOptions, submissionPayload } from '../../lib/feedbackForm.js'
import '../../eventPortal.css'
import StatusBadge from '../StatusBadge.jsx'

function dateTime(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

function AnswerField({ question, value, onChange }) {
  const options = questionOptions(question)
  const name = `feedback-${question.id}`
  switch (question.answer_type) {
    case 'short_answer':
      return <input className="ep-field-input" type="text" maxLength={500} value={value || ''} onChange={(event) => onChange(event.target.value)} />
    case 'long_answer':
      return <textarea className="ep-field-input" rows={4} maxLength={5000} value={value || ''} onChange={(event) => onChange(event.target.value)} />
    case 'single_choice':
      return <div className="ep-options">{options.map((option) => <label key={option}><input type="radio" name={name} checked={value === option} onChange={() => onChange(option)} />{option}</label>)}</div>
    case 'multiple_choice': {
      const selected = Array.isArray(value) ? value : []
      return <div className="ep-options">{options.map((option) => <label key={option}><input type="checkbox" checked={selected.includes(option)} onChange={(event) => onChange(event.target.checked ? [...selected, option] : selected.filter((item) => item !== option))} />{option}</label>)}</div>
    }
    case 'dropdown':
      return <select className="ep-field-input" value={value || ''} onChange={(event) => onChange(event.target.value || null)}><option value="">Choose…</option>{options.map((option) => <option key={option} value={option}>{option}</option>)}</select>
    case 'rating':
      return (
        <div className="ep-stars" role="radiogroup" aria-label="Rating">
          {[1, 2, 3, 4, 5].map((rating) => (
            <button type="button" key={rating} role="radio" aria-checked={value === rating} className={value >= rating ? 'on' : ''} onClick={() => onChange(rating)} aria-label={`${rating} star${rating > 1 ? 's' : ''}`}>
              <Star size={26} fill={value >= rating ? 'currentColor' : 'none'} />
            </button>
          ))}
        </div>
      )
    case 'yes_no':
      return <div className="ep-options">{[['Yes', true], ['No', false]].map(([label, choice]) => <label key={label}><input type="radio" name={name} checked={value === choice} onChange={() => onChange(choice)} />{label}</label>)}</div>
    default:
      return <div className="ep-options">{['😡', '😕', '😐', '😊', '🤩'].map((emoji) => <label key={emoji}><input type="radio" name={name} checked={value === emoji} onChange={() => onChange(emoji)} /><span style={{ fontSize: 22 }}>{emoji}</span></label>)}</div>
  }
}

// The student's compact feedback card for one event; the form opens in a modal.
export default function FeedbackFormCard({ basePath, eventTitle }) {
  const [state, setState] = useState(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState({})
  const [busy, setBusy] = useState(false)
  const [formError, setFormError] = useState('')
  const [confirmation, setConfirmation] = useState('')

  const load = useCallback(async () => {
    try {
      setState(await portalApi(`${basePath}respond/`))
      setError('')
    } catch (loadError) {
      setState(null)
      setError(loadError.status === 403 ? 'Feedback is for registered participants of this event.' : loadError.message || 'Feedback could not be loaded.')
    }
  }, [basePath])

  useEffect(() => { load() }, [load])

  function openForm() {
    setDraft(state?.submitted ? draftFromAnswers(state.answers) : {})
    setFormError('')
    setConfirmation('')
    setOpen(true)
  }

  async function submit(event) {
    event.preventDefault()
    const questions = state?.form?.questions || []
    const missing = missingRequired(questions, draft)
    if (missing.length) {
      setFormError(`Answer the required question${missing.length > 1 ? 's' : ''}: ${missing.join(', ')}.`)
      return
    }
    setBusy(true)
    setFormError('')
    try {
      const result = await portalApi(`${basePath}respond/`, { method: 'POST', body: JSON.stringify(submissionPayload(questions, draft)) })
      setConfirmation(result?.detail || 'Feedback submitted successfully.')
      await load()
    } catch (submitError) {
      setFormError(submitError.message || 'Your feedback could not be submitted.')
    } finally {
      setBusy(false)
    }
  }

  let status = 'Not open yet'
  let tone = 'draft'
  let hint = 'The lead has not opened feedback for this event yet.'
  if (error) { status = 'Unavailable'; tone = 'closed'; hint = error }
  else if (state?.submitted) {
    status = 'Submitted'; tone = 'submitted'
    hint = `Thank you — submitted ${dateTime(state.submitted_at)}${state.updated_at ? `, edited ${dateTime(state.updated_at)}` : ''}.`
  } else if (state?.status === 'closed') { status = 'Closed'; tone = 'closed'; hint = 'This feedback form is closed.' }
  else if (state?.available) { status = 'Open'; tone = 'published'; hint = state.welcome_message || 'Share how this event went for you.' }

  const canEdit = state?.can_submit
  const questions = state?.form?.questions || []

  return (
    <>
      <article className="ep-feedback-card">
        <div>
          <span className="portal-kicker">FEEDBACK</span>
          <h4>{state?.title || eventTitle}</h4>
          <p className="ep-small">{hint}</p>
        </div>
        <div className="ep-actions">
          <StatusBadge className="ep-badge" status={tone} label={status} />
          {(canEdit || state?.submitted) && (
            <button type="button" className={canEdit && !state?.submitted ? 'portal-primary-button' : 'portal-secondary-button'} onClick={openForm}>
              <ClipboardList size={15} /> {state?.submitted ? (canEdit ? 'View or edit response' : 'View my response') : 'View Form'}
            </button>
          )}
        </div>
      </article>

      {open && (
        <div className="ep-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setOpen(false) }}>
          <section className="ep-modal" role="dialog" aria-modal="true" aria-label="Feedback form">
            <div className="ep-modal-head">
              <div><span className="portal-kicker">FEEDBACK</span><h2>{state?.title || eventTitle}</h2></div>
              <button type="button" className="ep-icon-button" onClick={() => setOpen(false)} aria-label="Close"><X size={17} /></button>
            </div>
            {confirmation ? (
              <div className="ep-thanks">
                <CheckCircle2 size={34} />
                <h3>{confirmation}</h3>
                <p className="ep-muted">Thank you for helping SLTC improve {eventTitle}.</p>
                <button type="button" className="portal-primary-button" onClick={() => setOpen(false)}>Done</button>
              </div>
            ) : canEdit ? (
              <form className="ep-stack" onSubmit={submit} noValidate>
                {state.welcome_message && <p className="ep-muted">{state.welcome_message}</p>}
                {state.submitted && <div className="ep-alert warning"><span>You already responded. Submitting again replaces your earlier answers.</span></div>}
                {questions.map((question, index) => (
                  <fieldset className="ep-question" key={question.id}>
                    <legend>{index + 1}. {question.text}{question.is_required && <span aria-label="required"> *</span>}</legend>
                    <div className="ep-field"><AnswerField question={question} value={draft[question.id]} onChange={(value) => setDraft((current) => ({ ...current, [question.id]: value }))} /></div>
                  </fieldset>
                ))}
                {formError && <div className="ep-alert error" role="alert"><span>{formError}</span></div>}
                <div className="ep-actions" style={{ justifyContent: 'flex-end' }}>
                  <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => setOpen(false)}>Cancel</button>
                  <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Submitting…' : state.submitted ? 'Update response' : 'Submit feedback'}</button>
                </div>
              </form>
            ) : (
              <div className="ep-answer-list">
                {(state?.answers || []).map((answer, index) => (
                  <article key={`${answer.question_id}-${index}`}><strong>{index + 1}. {answer.question_text}</strong><p>{formatAnswer(answer.value)}</p></article>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </>
  )
}
