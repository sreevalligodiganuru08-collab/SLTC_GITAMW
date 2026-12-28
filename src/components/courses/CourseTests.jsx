import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowDown, ArrowLeft, ArrowUp, BarChart3, CircleCheck, CircleX, ClipboardList, Clock, Eye, Pencil, Plus, Send, Timer, Trash2, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import StatusBadge from '../StatusBadge.jsx'
import {
  EmptyPanel, Linkified, ProgressBar, TEST_TYPES, dateLabel, fromLocalInput, jsonBody, moduleName, percentLabel, toLocalInput,
  useCourseAction, useCourseData,
} from './courseUtils.jsx'

const STATE_LABELS = { upcoming: 'Upcoming', open: 'Open now', closed: 'Closed' }
let questionKey = 0
const nextKey = () => { questionKey += 1; return `new-${questionKey}` }
const blankQuestion = () => ({ key: nextKey(), prompt: '', options: ['', ''], answer: null, marks: 1 })

function countdown(ms) {
  const total = Math.max(0, Math.floor(ms / 1000))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = String(total % 60).padStart(2, '0')
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${seconds}` : `${minutes}:${seconds}`
}

function windowLabel(test) {
  return `${dateLabel(test.opens_at)} — ${dateLabel(test.closes_at)}`
}

/* ------------------------------------------------------------------ student */

export function TestRunner({ test, notify, onExit, onFinished }) {
  const [answers, setAnswers] = useState(() => test.attempt?.answers || {})
  const [current, setCurrent] = useState(0)
  const [saveState, setSaveState] = useState('saved')
  const [submitting, setSubmitting] = useState(false)
  const [now, setNow] = useState(() => Date.now())
  const deadline = useMemo(() => new Date(test.attempt.deadline).getTime(), [test.attempt.deadline])
  const answersRef = useRef(answers)
  const lastSaved = useRef(JSON.stringify(answers))
  const finished = useRef(false)
  const questions = test.questions || []
  const question = questions[current]
  const remaining = deadline - now
  const answeredCount = questions.filter((item) => answers[item.id] !== undefined).length

  useEffect(() => { answersRef.current = answers }, [answers])
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  const finish = useCallback(async ({ auto = false } = {}) => {
    if (finished.current) return
    finished.current = true
    setSubmitting(true)
    try {
      const result = await portalApi(`/api/course-tests/${test.id}/submit/`, { method: 'POST', ...jsonBody({ answers: answersRef.current }) })
      onFinished(result, auto ? 'Time is up — your answers were submitted automatically.' : 'Test submitted.')
    } catch (submitError) {
      if (submitError.status === 400 && /already been submitted/i.test(submitError.message)) {
        onFinished(null, 'This test was already submitted.')
        return
      }
      finished.current = false
      setSubmitting(false)
      notify.error(submitError.message || 'Your test could not be submitted. Check your connection and try again.')
    }
  }, [notify, onFinished, test.id])

  // Autosave answers shortly after each change.
  useEffect(() => {
    const snapshot = JSON.stringify(answers)
    if (snapshot === lastSaved.current || finished.current) return undefined
    setSaveState('pending')
    const timer = window.setTimeout(async () => {
      setSaveState('saving')
      try {
        await portalApi(`/api/course-tests/${test.id}/attempt/`, { method: 'PATCH', ...jsonBody({ answers }) })
        lastSaved.current = snapshot
        setSaveState(JSON.stringify(answersRef.current) === snapshot ? 'saved' : 'pending')
      } catch (saveError) {
        setSaveState('error')
        if (/time is up|already been submitted/i.test(saveError.message || '')) {
          finished.current = true
          onFinished(null, saveError.message)
        }
      }
    }, 1200)
    return () => window.clearTimeout(timer)
  }, [answers, onFinished, test.id])

  useEffect(() => {
    if (remaining <= 0 && !finished.current) finish({ auto: true })
  }, [remaining, finish])

  useEffect(() => {
    const warn = (event) => { if (!finished.current) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [])

  const choose = (questionId, index) => setAnswers((currentAnswers) => ({ ...currentAnswers, [questionId]: index }))
  const submit = () => {
    const unanswered = questions.length - answeredCount
    const message = unanswered
      ? `You have ${unanswered} unanswered question${unanswered === 1 ? '' : 's'}. Submit anyway? You cannot change answers after submitting.`
      : 'Submit your test? You cannot change answers after submitting.'
    if (window.confirm(message)) finish()
  }
  const exit = () => {
    if (window.confirm('Leave the test for now? Your answers are saved, but the timer keeps running.')) onExit()
  }

  if (!question) return <EmptyPanel title="This test has no questions" detail="Ask your instructor to check the test." />

  return (
    <section className="course-test-runner">
      <header className="course-test-runner-bar">
        <button type="button" className="portal-small-button" onClick={exit}><ArrowLeft size={15} /> Save &amp; exit</button>
        <div>
          <strong>{test.title}</strong>
          <small>{answeredCount} of {questions.length} answered · {saveState === 'saving' ? 'Saving…' : saveState === 'pending' ? 'Unsaved changes' : saveState === 'error' ? 'Not saved — retrying on next answer' : 'All answers saved'}</small>
        </div>
        <span className={`course-timer${remaining < 60000 ? ' is-critical' : remaining < 300000 ? ' is-low' : ''}`} role="timer" aria-live="off"><Timer size={16} /> {countdown(remaining)}</span>
      </header>
      <ProgressBar value={(answeredCount / questions.length) * 100} label="Questions answered" />
      <div className="course-test-runner-body">
        <nav className="course-question-nav" aria-label="Questions">
          {questions.map((item, index) => (
            <button
              type="button"
              key={item.id}
              className={`${index === current ? 'is-current' : ''}${answers[item.id] !== undefined ? ' is-answered' : ''}`}
              aria-current={index === current ? 'step' : undefined}
              aria-label={`Question ${index + 1}${answers[item.id] !== undefined ? ', answered' : ''}`}
              onClick={() => setCurrent(index)}
            >{index + 1}</button>
          ))}
        </nav>
        <fieldset className="course-question">
          <legend>
            <span>Question {current + 1} of {questions.length} · {question.marks} mark{question.marks === 1 ? '' : 's'}</span>
            <strong><Linkified text={question.prompt} /></strong>
          </legend>
          <div className="course-options">
            {question.options.map((option, index) => (
              <label key={index} className={answers[question.id] === index ? 'is-selected' : ''}>
                <input type="radio" name={`question-${question.id}`} checked={answers[question.id] === index} onChange={() => choose(question.id, index)} />
                <span className="course-option-letter">{String.fromCharCode(65 + index)}</span>
                <span>{option}</span>
              </label>
            ))}
          </div>
          <div className="course-question-actions">
            {answers[question.id] !== undefined && (
              <button type="button" className="portal-small-button" onClick={() => setAnswers((currentAnswers) => {
                const nextAnswers = { ...currentAnswers }
                delete nextAnswers[question.id]
                return nextAnswers
              })}>Clear answer</button>
            )}
            <span />
            <button type="button" className="portal-secondary-button" disabled={current === 0} onClick={() => setCurrent(current - 1)}>Previous</button>
            {current < questions.length - 1
              ? <button type="button" className="portal-primary-button" onClick={() => setCurrent(current + 1)}>Next question</button>
              : <button type="button" className="portal-primary-button" disabled={submitting} onClick={submit}><Send size={15} /> {submitting ? 'Submitting…' : 'Submit test'}</button>}
          </div>
        </fieldset>
      </div>
      {current < questions.length - 1 && (
        <div className="course-test-runner-footer">
          <button type="button" className="portal-secondary-button" disabled={submitting} onClick={submit}><Send size={15} /> {submitting ? 'Submitting…' : 'Submit test now'}</button>
        </div>
      )}
    </section>
  )
}

export function TestReview({ test, onBack }) {
  const review = test.review || []
  return (
    <section className="course-section">
      <div className="course-section-heading">
        <div>
          <span className="portal-kicker">ANSWER REVIEW</span>
          <h3>{test.title}</h3>
          <p>Score {test.attempt.score} / {test.attempt.max_score} · {percentLabel(test.attempt.max_score ? Math.round((100 * test.attempt.score) / test.attempt.max_score) : 0)}</p>
        </div>
        <button type="button" className="portal-secondary-button" onClick={onBack}><ArrowLeft size={15} /> All tests</button>
      </div>
      <ol className="course-review-list">
        {review.map((item) => {
          const correct = item.selected === item.answer
          return (
            <li key={item.id} className={correct ? 'is-correct' : 'is-wrong'}>
              <header>
                {correct ? <CircleCheck size={18} /> : <CircleX size={18} />}
                <strong><Linkified text={item.prompt} /></strong>
                <small>{correct ? item.marks : 0} / {item.marks}</small>
              </header>
              <ul>
                {item.options.map((option, index) => (
                  <li key={index} className={`${index === item.answer ? 'is-answer' : ''}${index === item.selected && !correct ? ' is-picked' : ''}`}>
                    <span className="course-option-letter">{String.fromCharCode(65 + index)}</span>
                    {option}
                    {index === item.answer && <em>Correct answer</em>}
                    {index === item.selected && !correct && <em>Your answer</em>}
                  </li>
                ))}
              </ul>
              {item.selected === null || item.selected === undefined ? <p className="course-muted">Not answered</p> : null}
            </li>
          )
        })}
      </ol>
    </section>
  )
}

export function StudentTestCard({ test, busy, onStart, onReview }) {
  const attempt = test.attempt
  const submitted = attempt?.status === 'submitted'
  const percent = submitted && attempt.max_score ? Math.round((100 * attempt.score) / attempt.max_score) : null
  let action = null
  if (submitted) {
    action = test.review
      ? <button type="button" className="portal-secondary-button" onClick={() => onReview(test)}><Eye size={15} /> Review answers</button>
      : <small className="course-muted">Answers are revealed after the test closes.</small>
  } else if (attempt && test.state !== 'upcoming') {
    action = <button type="button" className="portal-primary-button" disabled={busy} onClick={() => onStart(test)}><Timer size={15} /> Resume test</button>
  } else if (test.state === 'open') {
    action = <button type="button" className="portal-primary-button" disabled={busy} onClick={() => onStart(test)}>Start test</button>
  } else if (test.state === 'upcoming') {
    action = <small className="course-muted">Opens {dateLabel(test.opens_at)}</small>
  } else {
    action = <small className="course-muted">You did not attempt this test.</small>
  }
  return (
    <article className="course-test-card">
      <div className="course-test-card-top">
        <span className="course-tag tone-navy">{TEST_TYPES[test.test_type]}</span>
        <StatusBadge className="course-tag" status={submitted ? 'submitted' : attempt ? 'in_progress' : test.state} label={submitted ? 'Submitted' : attempt ? 'In progress' : STATE_LABELS[test.state]} />
      </div>
      <h4>{test.title}</h4>
      {test.topic && <p className="course-muted">{test.topic}</p>}
      <dl className="course-mini-facts">
        <div><dt>Window</dt><dd>{windowLabel(test)}</dd></div>
        <div><dt>Duration</dt><dd>{test.duration_minutes} min</dd></div>
        <div><dt>Questions</dt><dd>{test.question_count} · {test.total_marks} marks</dd></div>
        {submitted && <div><dt>Your score</dt><dd><strong>{attempt.score} / {attempt.max_score}</strong> ({percent}%)</dd></div>}
      </dl>
      {test.instructions && !submitted && <p className="course-test-instructions"><Linkified text={test.instructions} /></p>}
      <div className="course-card-actions">{action}</div>
    </article>
  )
}

function StudentTests({ course, notify }) {
  const tests = useCourseData(`/api/courses/${course.id}/tests/`)
  const [busy, run] = useCourseAction(notify)
  const [active, setActive] = useState(null)
  const [reviewing, setReviewing] = useState(null)
  const { reload } = tests

  const start = async (test) => {
    if (!test.attempt && !window.confirm(`Start "${test.title}"? You will have ${test.duration_minutes} minutes and the timer cannot be paused.`)) return
    const result = await run(() => portalApi(`/api/course-tests/${test.id}/start/`, { method: 'POST' }))
    if (!result.ok) return
    if (result.result.attempt?.status === 'in_progress') setActive(result.result)
    else { notify.success('This test was already submitted.'); reload({ quiet: true }) }
  }
  const finished = useCallback((result, message) => {
    setActive(null)
    if (result?.attempt?.status === 'submitted') {
      notify.success(`${message} Score: ${result.attempt.score} / ${result.attempt.max_score}.`)
    } else {
      notify.success(message)
    }
    reload({ quiet: true })
  }, [notify, reload])
  const exitRunner = useCallback(() => { setActive(null); reload({ quiet: true }) }, [reload])

  if (active) return <TestRunner test={active} notify={notify} onExit={exitRunner} onFinished={finished} />
  if (reviewing) return <TestReview test={reviewing} onBack={() => setReviewing(null)} />
  if (tests.loading) return <div className="portal-loading-inline">Loading tests…</div>
  if (tests.error) return <EmptyPanel title="Tests unavailable" detail={tests.error} />

  const list = tests.data || []
  const groups = [
    ['Open now', list.filter((test) => test.state === 'open' && test.attempt?.status !== 'submitted')],
    ['Upcoming', list.filter((test) => test.state === 'upcoming')],
    ['Completed & closed', list.filter((test) => test.state === 'closed' || test.attempt?.status === 'submitted')],
  ].filter(([, items]) => items.length)

  return (
    <div className="course-panel-stack">
      <section className="course-section">
        <div className="course-section-heading">
          <div><span className="portal-kicker">ONLINE TESTS</span><h3>Topic, weekly and class tests</h3><p>Each test has a fixed window and a timer. Answers save automatically while you work.</p></div>
        </div>
        {groups.length === 0 ? (
          <EmptyPanel icon={ClipboardList} title="No tests yet" detail="Tests published by your instructor will appear here with their dates and timings." />
        ) : groups.map(([label, items]) => (
          <div className="course-group" key={label}>
            <h4 className="course-subheading">{label} <span>{items.length}</span></h4>
            <div className="course-card-grid">
              {items.map((test) => <StudentTestCard key={test.id} test={test} busy={busy} onStart={start} onReview={setReviewing} />)}
            </div>
          </div>
        ))}
      </section>
    </div>
  )
}

/* ------------------------------------------------------------------ lead */

function TestBuilder({ course, initial, modules, notify, onCancel, onSaved }) {
  const locked = (initial?.attempt_count || 0) > 0
  const [values, setValues] = useState(() => {
    const opens = initial?.opens_at || ''
    return {
      title: initial?.title || '',
      test_type: initial?.test_type || 'topic',
      topic: initial?.topic || '',
      instructions: initial?.instructions || '',
      opens_at: toLocalInput(opens),
      closes_at: toLocalInput(initial?.closes_at),
      duration_minutes: initial?.duration_minutes || 30,
      module: initial?.module ?? '',
      is_required: initial?.is_required ?? true,
    }
  })
  const [questions, setQuestions] = useState(() => (
    initial?.questions?.length ? initial.questions.map((item) => ({ ...item, key: item.id, options: [...item.options] })) : [blankQuestion()]
  ))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const update = (key, value) => setValues((current) => ({ ...current, [key]: value }))
  const updateQuestion = (index, patch) => setQuestions((current) => current.map((item, i) => (i === index ? { ...item, ...patch } : item)))
  const moveQuestion = (index, delta) => setQuestions((current) => {
    const next = [...current]
    const [item] = next.splice(index, 1)
    next.splice(index + delta, 0, item)
    return next
  })
  const totalMarks = questions.reduce((sum, item) => sum + (Number(item.marks) || 0), 0)

  const save = async (publish) => {
    setError('')
    if (!values.title.trim()) { setError('Enter a test title.'); return }
    if (!values.opens_at || !values.closes_at) { setError('Choose when the test opens and closes.'); return }
    if (values.closes_at <= values.opens_at) { setError('The test must close after it opens.'); return }
    const duration = Number(values.duration_minutes)
    if (!Number.isInteger(duration) || duration < 1 || duration > 300) { setError('Duration must be from 1 to 300 minutes.'); return }
    if (!locked) {
      for (const [index, item] of questions.entries()) {
        const label = `Question ${index + 1}`
        if (!item.prompt.trim()) { setError(`${label}: enter the question.`); return }
        if (item.options.some((option) => !option.trim())) { setError(`${label}: every option needs text.`); return }
        if (new Set(item.options.map((option) => option.trim().toLowerCase())).size !== item.options.length) { setError(`${label}: options must be different.`); return }
        if (item.answer === null || item.answer === undefined || item.answer >= item.options.length) { setError(`${label}: choose the correct option.`); return }
        const marks = Number(item.marks)
        if (!Number.isInteger(marks) || marks < 1 || marks > 100) { setError(`${label}: marks must be from 1 to 100.`); return }
      }
      if (publish && !questions.length) { setError('Add at least one question before publishing.'); return }
    }
    const payload = {
      ...values,
      title: values.title.trim(),
      topic: values.topic.trim(),
      instructions: values.instructions.trim(),
      opens_at: fromLocalInput(values.opens_at),
      closes_at: fromLocalInput(values.closes_at),
      duration_minutes: duration,
      module: values.module === '' ? null : Number(values.module),
      is_published: publish,
    }
    if (!locked) {
      payload.questions = questions.map(({ key, ...item }) => ({
        ...(item.id ? { id: item.id } : {}),
        prompt: item.prompt.trim(),
        options: item.options.map((option) => option.trim()),
        answer: Number(item.answer),
        marks: Number(item.marks),
      }))
    }
    setBusy(true)
    try {
      const saved = await portalApi(initial ? `/api/course-tests/${initial.id}/` : `/api/courses/${course.id}/tests/`, {
        method: initial ? 'PATCH' : 'POST',
        ...jsonBody(payload),
      })
      onSaved(saved, publish ? 'Test saved and published to students.' : 'Test saved as a draft.')
    } catch (saveError) {
      setError(saveError.message || 'The test could not be saved.')
      notify.clear()
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="course-section course-test-builder" onSubmit={(event) => { event.preventDefault(); save(initial?.is_published ?? false) }}>
      <div className="course-section-heading">
        <div><span className="portal-kicker">{initial ? 'EDIT ONLINE TEST' : 'CREATE ONLINE TEST'}</span><h3>{initial ? initial.title : 'New test'}</h3><p>Multiple-choice questions are marked automatically. Correct answers are shown to students only after the test closes.</p></div>
        <button type="button" className="portal-icon-button" onClick={onCancel} aria-label="Close test builder"><X size={18} /></button>
      </div>
      <div className="course-form-grid">
        <label className="course-form-wide">Test title<input required maxLength={180} value={values.title} onChange={(event) => update('title', event.target.value)} placeholder="e.g. Week 2 · Arrays and loops" /></label>
        <label className="course-form-wide">Module <span className="course-field-hint">Required tests count towards this module&apos;s completion</span>
          <select value={values.module} onChange={(event) => update('module', event.target.value)}>
            <option value="">Course-wide (not part of a module)</option>
            {(modules || []).map((module, index) => <option key={module.id} value={module.id}>Module {index + 1} · {module.title}</option>)}
          </select>
        </label>
        <label className="course-check course-form-wide"><input type="checkbox" checked={values.is_required} disabled={values.module === ''} onChange={(event) => update('is_required', event.target.checked)} /> Required to complete the module <small>{values.module === '' ? 'choose a module first' : 'submitting the attempt completes it'}</small></label>
        <label>Test type<select value={values.test_type} onChange={(event) => update('test_type', event.target.value)}>{Object.entries(TEST_TYPES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
        <label>Topic <span className="course-field-hint">Optional</span><input maxLength={180} value={values.topic} onChange={(event) => update('topic', event.target.value)} placeholder="e.g. JavaScript basics" /></label>
        <label>Opens at<input type="datetime-local" required value={values.opens_at} onChange={(event) => update('opens_at', event.target.value)} /></label>
        <label>Closes at<input type="datetime-local" required min={values.opens_at || undefined} value={values.closes_at} onChange={(event) => update('closes_at', event.target.value)} /></label>
        <label>Duration (minutes)<input type="number" min={1} max={300} required value={values.duration_minutes} onChange={(event) => update('duration_minutes', event.target.value)} /></label>
        <label className="course-form-wide">Instructions <span className="course-field-hint">Optional · shown before students start</span><textarea rows={2} value={values.instructions} onChange={(event) => update('instructions', event.target.value)} /></label>
      </div>

      <div className="course-subheading-row">
        <h4 className="course-subheading">Questions <span>{questions.length} question{questions.length === 1 ? '' : 's'} · {totalMarks} mark{totalMarks === 1 ? '' : 's'}</span></h4>
        {!locked && <button type="button" className="portal-small-button" onClick={() => setQuestions((current) => [...current, blankQuestion()])}><Plus size={14} /> Add question</button>}
      </div>
      {locked ? (
        <p className="portal-alert">Students have already started this test, so its questions are locked. You can still change the title, window, duration and instructions.</p>
      ) : (
        <ol className="course-question-editor">
          {questions.map((item, index) => (
            <li key={item.key || item.id}>
              <div className="course-question-editor-head">
                <strong>Question {index + 1}</strong>
                <label className="course-marks-field">Marks<input type="number" min={1} max={100} value={item.marks} onChange={(event) => updateQuestion(index, { marks: event.target.value })} /></label>
                <div className="course-row-actions">
                  <button type="button" className="portal-small-button" disabled={index === 0} onClick={() => moveQuestion(index, -1)} aria-label="Move question up"><ArrowUp size={14} /></button>
                  <button type="button" className="portal-small-button" disabled={index === questions.length - 1} onClick={() => moveQuestion(index, 1)} aria-label="Move question down"><ArrowDown size={14} /></button>
                  <button type="button" className="portal-small-button portal-danger-button" disabled={questions.length === 1} onClick={() => setQuestions((current) => current.filter((_, i) => i !== index))} aria-label="Remove question"><Trash2 size={14} /></button>
                </div>
              </div>
              <textarea rows={2} maxLength={2000} value={item.prompt} onChange={(event) => updateQuestion(index, { prompt: event.target.value })} placeholder="Type the question" aria-label={`Question ${index + 1} text`} />
              <div className="course-option-editor" role="radiogroup" aria-label={`Correct option for question ${index + 1}`}>
                {item.options.map((option, optionIndex) => (
                  <div key={optionIndex} className={item.answer === optionIndex ? 'is-correct' : ''}>
                    <label className="course-correct-pick" title="Mark as the correct answer">
                      <input type="radio" name={`answer-${item.key || item.id}`} checked={item.answer === optionIndex} onChange={() => updateQuestion(index, { answer: optionIndex })} />
                      <span className="course-option-letter">{String.fromCharCode(65 + optionIndex)}</span>
                    </label>
                    <input maxLength={500} value={option} onChange={(event) => updateQuestion(index, { options: item.options.map((value, i) => (i === optionIndex ? event.target.value : value)) })} placeholder={`Option ${String.fromCharCode(65 + optionIndex)}`} aria-label={`Option ${String.fromCharCode(65 + optionIndex)}`} />
                    {item.options.length > 2 && (
                      <button type="button" className="portal-icon-button" aria-label="Remove option" onClick={() => updateQuestion(index, {
                        options: item.options.filter((_, i) => i !== optionIndex),
                        answer: item.answer === optionIndex ? null : item.answer > optionIndex ? item.answer - 1 : item.answer,
                      })}><X size={14} /></button>
                    )}
                  </div>
                ))}
              </div>
              <div className="course-option-editor-foot">
                {item.options.length < 6 && <button type="button" className="portal-small-button" onClick={() => updateQuestion(index, { options: [...item.options, ''] })}><Plus size={14} /> Add option</button>}
                <small className={item.answer === null || item.answer === undefined ? 'course-warning-text' : 'course-muted'}>{item.answer === null || item.answer === undefined ? 'Select the radio button next to the correct option.' : `Correct answer: ${String.fromCharCode(65 + item.answer)}`}</small>
              </div>
            </li>
          ))}
        </ol>
      )}

      {error && <p className="portal-error" role="alert">{error}</p>}
      <div className="portal-editor-actions">
        <button type="button" className="portal-secondary-button" onClick={onCancel}>Cancel</button>
        {initial?.is_published
          ? <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Saving…' : 'Save published test'}</button>
          : <>
            <button type="submit" className="portal-secondary-button" disabled={busy}>{busy ? 'Saving…' : 'Save draft'}</button>
            <button type="button" className="portal-primary-button" disabled={busy} onClick={() => { if (window.confirm('Publish this test? Eligible students will see it and can attempt it during its window.')) save(true) }}>Save &amp; publish</button>
          </>}
      </div>
    </form>
  )
}

function TestResults({ testId, onBack }) {
  const results = useCourseData(`/api/course-tests/${testId}/results/`)
  if (results.loading) return <div className="portal-loading-inline">Loading results…</div>
  if (results.error) return <EmptyPanel title="Results unavailable" detail={results.error} />
  const { test, attempts, summary, questions } = results.data
  return (
    <div className="course-panel-stack">
      <section className="course-section">
        <div className="course-section-heading">
          <div><span className="portal-kicker">TEST RESULTS</span><h3>{test.title}</h3><p>{TEST_TYPES[test.test_type]} · {windowLabel(test)}</p></div>
          <button type="button" className="portal-secondary-button" onClick={onBack}><ArrowLeft size={15} /> All tests</button>
        </div>
        <div className="hackathon-overview-stats">
          <article><span>Submitted</span><strong>{summary.submitted} / {summary.assigned}</strong></article>
          <article><span>Average</span><strong>{percentLabel(summary.average_percent)}</strong></article>
          <article><span>Highest</span><strong>{percentLabel(summary.highest_percent)}</strong></article>
          <article><span>Lowest</span><strong>{percentLabel(summary.lowest_percent)}</strong></article>
        </div>
      </section>
      <section className="course-section">
        <h4 className="course-subheading">Students <span>{attempts.length}</span></h4>
        {attempts.length === 0 ? <EmptyPanel title="No attempts yet" detail="Scores appear here as students submit." /> : (
          <div className="course-table-wrap">
            <table className="course-table">
              <thead><tr><th>Student</th><th>Branch · Year</th><th>Status</th><th>Submitted</th><th>Score</th></tr></thead>
              <tbody>
                {attempts.map((attempt) => (
                  <tr key={attempt.student.id}>
                    <td><strong>{attempt.student.full_name}</strong><small>{attempt.student.roll_number || attempt.student.username}</small></td>
                    <td>{attempt.student.branch} · {attempt.student.year_of_study ? `Year ${attempt.student.year_of_study}` : ''}</td>
                    <td><StatusBadge className="course-tag" status={attempt.status === 'submitted' ? 'submitted' : 'in_progress'} /></td>
                    <td>{attempt.submitted_at ? dateLabel(attempt.submitted_at) : '—'}</td>
                    <td>{attempt.status === 'submitted' ? <strong>{attempt.score} / {attempt.max_score}</strong> : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {questions.length > 0 && (
        <section className="course-section">
          <h4 className="course-subheading">Question analysis</h4>
          <ol className="course-question-stats">
            {questions.map((item) => {
              const percent = item.answered ? Math.round((100 * item.correct) / item.answered) : 0
              return (
                <li key={item.id}>
                  <span>{item.prompt}</span>
                  <ProgressBar value={percent} label="Answered correctly" />
                  <small>{item.correct} of {item.answered} correct{item.answered ? ` · ${percent}%` : ''}</small>
                </li>
              )
            })}
          </ol>
        </section>
      )}
    </div>
  )
}

function LeadTests({ course, notify, onCourseChanged }) {
  const tests = useCourseData(`/api/courses/${course.id}/tests/`)
  const modules = useCourseData(`/api/courses/${course.id}/modules/`)
  const moduleList = modules.data || []
  const [busy, run] = useCourseAction(notify)
  const [editing, setEditing] = useState(null)
  const [resultsFor, setResultsFor] = useState(null)
  const now = Date.now()

  if (resultsFor) return <TestResults testId={resultsFor} onBack={() => setResultsFor(null)} />
  if (editing) {
    return (
      <TestBuilder
        course={course}
        notify={notify}
        modules={moduleList}
        initial={editing === 'new' ? null : editing}
        onCancel={() => setEditing(null)}
        onSaved={(_, message) => { setEditing(null); notify.success(message); tests.reload({ quiet: true }); onCourseChanged?.() }}
      />
    )
  }
  if (tests.loading) return <div className="portal-loading-inline">Loading tests…</div>
  if (tests.error) return <EmptyPanel title="Tests unavailable" detail={tests.error} />

  const togglePublish = async (test) => {
    const publish = !test.is_published
    if (publish && !window.confirm(`Publish "${test.title}" to eligible students?`)) return
    const result = await run(() => portalApi(`/api/course-tests/${test.id}/`, { method: 'PATCH', ...jsonBody({ is_published: publish }) }), publish ? 'Test published.' : 'Test moved back to drafts.')
    if (result.ok) tests.reload({ quiet: true })
  }
  const remove = async (test) => {
    const warning = test.attempt_count ? ` ${test.attempt_count} student attempt${test.attempt_count === 1 ? '' : 's'} and scores will also be deleted.` : ''
    if (!window.confirm(`Delete "${test.title}"?${warning}`)) return
    const result = await run(() => portalApi(`/api/course-tests/${test.id}/`, { method: 'DELETE' }), 'Test deleted.')
    if (result.ok) { tests.reload({ quiet: true }); onCourseChanged?.() }
  }

  const list = tests.data || []
  return (
    <section className="course-section">
      <div className="course-section-heading">
        <div><span className="portal-kicker">CREATE ONLINE TESTS</span><h3>Tests</h3><p>Schedule topic, weekly and class tests with a timer. Scores are calculated automatically.</p></div>
        <button type="button" className="portal-primary-button" onClick={() => setEditing('new')}><Plus size={16} /> New test</button>
      </div>
      {list.length === 0 ? <EmptyPanel icon={ClipboardList} title="No tests yet" detail="Create a test, add questions, then publish it for your students." /> : (
        <div className="course-list">
          {list.map((test) => {
            const state = now < new Date(test.opens_at).getTime() ? 'upcoming' : now > new Date(test.closes_at).getTime() ? 'closed' : 'open'
            return (
              <article className="course-list-row" key={test.id}>
                <div className="course-list-main">
                  <div className="course-tag-row">
                    <span className="course-tag tone-navy">{TEST_TYPES[test.test_type]}</span>
                    {test.module && <span className="course-tag tone-navy">{moduleName(moduleList, test.module)}</span>}
                    {test.module && !test.is_required && <span className="course-tag tone-navy">Optional</span>}
                    <StatusBadge className="course-tag" status={test.is_published ? state : 'draft'} label={test.is_published ? STATE_LABELS[state] : 'Draft'} />
                  </div>
                  <h4>{test.title}</h4>
                  <small><Clock size={13} /> {windowLabel(test)} · {test.duration_minutes} min · {test.question_count} questions · {test.total_marks} marks</small>
                </div>
                <div className="course-list-stats">
                  <span><strong>{test.submitted_count}</strong> submitted</span>
                  <span><strong>{percentLabel(test.average_percent)}</strong> average</span>
                </div>
                <div className="course-row-actions">
                  <button type="button" className="portal-small-button" onClick={() => setResultsFor(test.id)}><BarChart3 size={14} /> Results</button>
                  <button type="button" className="portal-small-button" onClick={() => setEditing(test)}><Pencil size={14} /> Edit</button>
                  <button type="button" className="portal-small-button" disabled={busy} onClick={() => togglePublish(test)}>{test.is_published ? 'Unpublish' : 'Publish'}</button>
                  <button type="button" className="portal-small-button portal-danger-button" disabled={busy} onClick={() => remove(test)} aria-label={`Delete ${test.title}`}><Trash2 size={14} /></button>
                </div>
              </article>
            )
          })}
        </div>
      )}
    </section>
  )
}

export default function CourseTests({ course, isLead, notify, onCourseChanged }) {
  return isLead
    ? <LeadTests course={course} notify={notify} onCourseChanged={onCourseChanged} />
    : <StudentTests course={course} notify={notify} />
}
