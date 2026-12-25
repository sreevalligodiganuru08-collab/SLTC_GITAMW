import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { formatCountdown, remainingMs } from '../../lib/attendanceQr.js'

// A timed quiz attempt. The deadline is the server's; the countdown only mirrors it, and
// the attempt is submitted automatically when it reaches zero.
export default function QuizRunner({ sessionId, attempt, onFinished }) {
  // Answers survive a page refresh during the attempt (the deadline does not move).
  const storageKey = `sltc-quiz-${attempt.id}`
  const [answers, setAnswers] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem(storageKey) || '{}') } catch { return {} }
  })
  const [index, setIndex] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [, setTick] = useState(0)
  const receivedAt = useRef(Date.now())
  const submitted = useRef(false)
  const answersRef = useRef(answers)
  answersRef.current = answers
  useEffect(() => {
    try { sessionStorage.setItem(storageKey, JSON.stringify(answers)) } catch { /* storage full or blocked */ }
  }, [answers, storageKey])

  const questions = attempt.questions
  const totalMs = new Date(attempt.deadline).getTime() - new Date(attempt.started_at).getTime()
  const left = remainingMs(attempt.deadline, attempt.server_time, receivedAt.current)

  async function submit(auto) {
    if (submitted.current) return
    submitted.current = true
    setBusy(true)
    setError('')
    try {
      const body = await portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/quiz/submit/`, {
        method: 'POST', body: JSON.stringify({ answers: answersRef.current, auto_submitted: auto }),
      })
      try { sessionStorage.removeItem(storageKey) } catch { /* ignore */ }
      onFinished(body)
    } catch (submitError) {
      submitted.current = false
      setError(submitError.message || 'Your answers could not be submitted. Check your connection and try again.')
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    const timer = setInterval(() => {
      setTick((value) => value + 1)
      if (remainingMs(attempt.deadline, attempt.server_time, receivedAt.current) <= 0) submit(true)
    }, 500)
    return () => clearInterval(timer)
  }, [attempt.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const question = questions[index]
  const answered = questions.filter((item) => answers[item.id] !== undefined && answers[item.id] !== '').length
  const set = (value) => setAnswers((current) => ({ ...current, [question.id]: value }))
  const low = left !== null && left < 60000

  return (
    <div className="ep-stack">
      <div className="ep-timer">
        <div className={`ep-timer-row${low ? ' low' : ''}`}><span>Question {index + 1} of {questions.length} · {answered} answered</span><span aria-live="off">⏱ {formatCountdown(left)}</span></div>
        <div className="ep-progress" aria-hidden="true"><i style={{ width: `${Math.max(0, Math.min(100, (left / totalMs) * 100))}%` }} /></div>
      </div>
      {question && (
        <fieldset className="ep-question" key={question.id}>
          <legend>{index + 1}. {question.text}</legend>
          {question.kind === 'mcq' && <div className="ep-options" style={{ flexDirection: 'column', alignItems: 'stretch' }}>{question.options.map((option, optionIndex) => (
            <label key={optionIndex}><input type="radio" name={`q-${question.id}`} checked={answers[question.id] === optionIndex} onChange={() => set(optionIndex)} />{option}</label>
          ))}</div>}
          {question.kind === 'true_false' && <div className="ep-options">{[['True', true], ['False', false]].map(([label, value]) => (
            <label key={label}><input type="radio" name={`q-${question.id}`} checked={answers[question.id] === value} onChange={() => set(value)} />{label}</label>
          ))}</div>}
          {question.kind === 'short_answer' && <div className="ep-field"><input value={answers[question.id] || ''} maxLength={500} onChange={(event) => set(event.target.value)} placeholder="Type your answer" /></div>}
        </fieldset>
      )}
      {error && <div className="ep-alert error" role="alert"><span>{error}</span></div>}
      <div className="ep-actions" style={{ justifyContent: 'space-between' }}>
        <div className="ep-actions">
          <button type="button" className="portal-secondary-button" disabled={index === 0} onClick={() => setIndex(index - 1)}><ChevronLeft size={15} /> Previous</button>
          <button type="button" className="portal-secondary-button" disabled={index === questions.length - 1} onClick={() => setIndex(index + 1)}>Next <ChevronRight size={15} /></button>
        </div>
        <button type="button" className="portal-primary-button" disabled={busy} onClick={() => { if (answered === questions.length || window.confirm(`You answered ${answered} of ${questions.length} questions. Submit anyway?`)) submit(false) }}>{busy ? 'Submitting…' : 'Submit quiz'}</button>
      </div>
    </div>
  )
}
