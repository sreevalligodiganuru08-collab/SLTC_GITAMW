import { useEffect, useState } from 'react'
import { ArrowDown, ArrowUp, Plus, Trash2, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { moveItem } from '../../lib/feedbackForm.js'
import { dateTime } from './format.js'
import StatusBadge from '../StatusBadge.jsx'

const KINDS = [['mcq', 'Multiple choice'], ['true_false', 'True / False'], ['short_answer', 'Short answer']]

function blank(kind = 'mcq') {
  if (kind === 'true_false') return { kind, text: '', correct_answer: true, points: 1 }
  if (kind === 'short_answer') return { kind, text: '', accepted: '', points: 1 }
  return { kind, text: '', options: ['', ''], correct_answer: 0, points: 1 }
}

function fromServer(question) {
  if (question.kind === 'short_answer') return { ...question, accepted: (question.correct_answer || []).join('\n') }
  return { ...question }
}

function toServer(question) {
  const base = { kind: question.kind, text: question.text.trim(), points: Number(question.points) || 1 }
  if (question.kind === 'mcq') return { ...base, options: question.options.map((option) => option.trim()), correct_answer: Number(question.correct_answer) }
  if (question.kind === 'true_false') return { ...base, correct_answer: Boolean(question.correct_answer) }
  return { ...base, correct_answer: question.accepted.split('\n').map((item) => item.trim()).filter(Boolean) }
}

// The lead's editor for one session's timed quiz, plus its publish state and attempts.
export default function QuizEditor({ sessionId, onClose, onChanged }) {
  const [data, setData] = useState(null)
  const [questions, setQuestions] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function load() {
    try {
      const body = await portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/quiz/`)
      setData(body)
      setQuestions(body.questions.map(fromServer))
    } catch (loadError) {
      setError(loadError.message || 'The quiz could not be loaded.')
    }
  }
  useEffect(() => { load() }, [sessionId]) // eslint-disable-line react-hooks/exhaustive-deps

  const locked = Boolean(data?.attempts?.length)
  const update = (index, changes) => setQuestions((current) => current.map((question, at) => (at === index ? { ...question, ...changes } : question)))

  async function run(action, message) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await action()
      await load()
      onChanged?.()
      setNotice(message)
    } catch (actionError) {
      setError(actionError.message || 'The quiz could not be updated.')
    } finally {
      setBusy(false)
    }
  }

  const save = () => run(() => portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/quiz/`, {
    method: 'PUT', body: JSON.stringify({ questions: questions.map(toServer) }),
  }), 'Quiz questions saved.')
  const setStatus = (quizStatus, message) => run(() => portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/`, {
    method: 'PATCH', body: JSON.stringify({ quiz_status: quizStatus }),
  }), message)

  const quiz = data?.session?.quiz
  return (
    <div className="ep-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}>
      <section className="ep-modal wide" role="dialog" aria-modal="true" aria-label="Session quiz">
        <div className="ep-modal-head">
          <div>
            <span className="portal-kicker">SESSION QUIZ · {data?.session?.title}</span>
            <h2>Quiz questions</h2>
            {quiz && <p className="ep-small">{quiz.required ? 'Mandatory' : 'Optional'} · {quiz.duration_minutes} min · pass mark {quiz.pass_mark}% · {quiz.question_count || 'all'} question{quiz.question_count === 1 ? '' : 's'} per student · {quiz.max_attempts} attempt{quiz.max_attempts === 1 ? '' : 's'}</p>}
          </div>
          <div className="ep-actions">
            {quiz && <StatusBadge className="ep-badge" status={quiz.status} />}
            <button type="button" className="ep-icon-button" onClick={onClose} aria-label="Close"><X size={17} /></button>
          </div>
        </div>
        {!data && !error && <p className="ep-muted">Loading quiz…</p>}
        {(error || notice) && <div className={`ep-alert ${error ? 'error' : 'success'}`} role="status"><span>{error || notice}</span></div>}
        {locked && <div className="ep-alert warning"><span>Students have attempted this quiz, so its questions are locked to keep scoring fair.</span></div>}

        {data && (
          <>
            {questions.map((question, index) => (
              <article className="ep-builder-question" key={question.id || `new-${index}`}>
                <div className="ep-builder-question-top">
                  <strong>Question {index + 1}</strong>
                  {!locked && (
                    <div className="ep-actions">
                      <button type="button" className="portal-small-button" disabled={index === 0} onClick={() => setQuestions(moveItem(questions, index, index - 1))} aria-label="Move up"><ArrowUp size={13} /></button>
                      <button type="button" className="portal-small-button" disabled={index === questions.length - 1} onClick={() => setQuestions(moveItem(questions, index, index + 1))} aria-label="Move down"><ArrowDown size={13} /></button>
                      <button type="button" className="portal-small-button" onClick={() => setQuestions(questions.filter((_, at) => at !== index))}><Trash2 size={13} /> Delete</button>
                    </div>
                  )}
                </div>
                <div className="ep-grid-3">
                  <label className="ep-field">Type
                    <select value={question.kind} disabled={locked} onChange={(event) => update(index, { ...blank(event.target.value), text: question.text, points: question.points, id: undefined })}>
                      {KINDS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  </label>
                  <label className="ep-field">Points<input type="number" min={1} max={20} disabled={locked} value={question.points} onChange={(event) => update(index, { points: event.target.value })} /></label>
                </div>
                <label className="ep-field">Question<textarea rows={2} maxLength={1000} disabled={locked} value={question.text} onChange={(event) => update(index, { text: event.target.value })} /></label>
                {question.kind === 'mcq' && (
                  <div className="ep-field">Options — select the correct one
                    {question.options.map((option, optionIndex) => (
                      <div key={optionIndex} className="ep-actions" style={{ flexWrap: 'nowrap' }}>
                        <input type="radio" name={`correct-${index}`} disabled={locked} checked={Number(question.correct_answer) === optionIndex} onChange={() => update(index, { correct_answer: optionIndex })} aria-label={`Option ${optionIndex + 1} is correct`} />
                        <input value={option} disabled={locked} maxLength={200} placeholder={`Option ${optionIndex + 1}`} onChange={(event) => update(index, { options: question.options.map((item, at) => (at === optionIndex ? event.target.value : item)) })} />
                        {!locked && question.options.length > 2 && <button type="button" className="portal-small-button" onClick={() => update(index, {
                          options: question.options.filter((_, at) => at !== optionIndex),
                          correct_answer: Number(question.correct_answer) === optionIndex ? 0 : Number(question.correct_answer) > optionIndex ? Number(question.correct_answer) - 1 : Number(question.correct_answer),
                        })} aria-label="Remove option"><X size={13} /></button>}
                      </div>
                    ))}
                    {!locked && question.options.length < 8 && <button type="button" className="portal-small-button" style={{ width: 'fit-content' }} onClick={() => update(index, { options: [...question.options, ''] })}><Plus size={13} /> Option</button>}
                  </div>
                )}
                {question.kind === 'true_false' && (
                  <div className="ep-options">
                    {[['True', true], ['False', false]].map(([label, value]) => <label key={label}><input type="radio" name={`tf-${index}`} disabled={locked} checked={question.correct_answer === value} onChange={() => update(index, { correct_answer: value })} />{label} is correct</label>)}
                  </div>
                )}
                {question.kind === 'short_answer' && (
                  <label className="ep-field">Accepted answers (one per line; not case-sensitive)<textarea rows={2} disabled={locked} value={question.accepted} onChange={(event) => update(index, { accepted: event.target.value })} /></label>
                )}
              </article>
            ))}
            {!locked && (
              <div className="ep-actions">
                {KINDS.map(([kind, label]) => <button key={kind} type="button" className="portal-secondary-button" disabled={questions.length >= 50} onClick={() => setQuestions([...questions, blank(kind)])}><Plus size={14} /> {label}</button>)}
              </div>
            )}
            <div className="ep-actions" style={{ justifyContent: 'flex-end' }}>
              {!locked && <button type="button" className="portal-secondary-button" disabled={busy || !questions.length} onClick={save}>{busy ? 'Saving…' : 'Save questions'}</button>}
              {quiz?.status !== 'published'
                ? <button type="button" className="portal-primary-button" disabled={busy || !data.questions.length} onClick={() => setStatus('published', 'Quiz published. Joined students can start it now.')}>Publish quiz</button>
                : <button type="button" className="portal-secondary-button" disabled={busy || quiz.required} title={quiz.required ? 'Make the quiz optional in the session settings before closing it.' : ''} onClick={() => setStatus('closed', 'Quiz closed.')}>Close quiz</button>}
            </div>

            <section className="ep-stack">
              <h4 style={{ margin: 0, color: '#102a52' }}>Attempts ({data.attempts.length})</h4>
              {data.attempts.length ? (
                <div className="ep-table-wrap"><table className="ep-table">
                  <thead><tr><th>Student</th><th>Attempt</th><th>Score</th><th>Result</th><th>Submitted</th></tr></thead>
                  <tbody>{data.attempts.map((attempt) => (
                    <tr key={`${attempt.registration_id}-${attempt.attempt}`}>
                      <td><strong>{attempt.name}</strong><small>{attempt.username}</small></td>
                      <td>{attempt.attempt}</td>
                      <td>{attempt.status === 'in_progress' ? '—' : `${attempt.score}/${attempt.total} (${attempt.percentage}%)`}</td>
                      <td><StatusBadge className="ep-badge" status={attempt.status === 'in_progress' ? 'in_progress' : attempt.passed ? 'passed' : attempt.status === 'expired' ? 'expired' : 'failed'}>{attempt.status === 'in_progress' ? 'In progress' : attempt.passed ? 'Passed' : attempt.status === 'expired' ? 'Timed out' : 'Not passed'}</StatusBadge>{attempt.auto_submitted && <small>Auto-submitted</small>}</td>
                      <td>{dateTime(attempt.submitted_at)}</td>
                    </tr>
                  ))}</tbody>
                </table></div>
              ) : <p className="ep-muted">No attempts yet.</p>}
            </section>
          </>
        )}
      </section>
    </div>
  )
}
