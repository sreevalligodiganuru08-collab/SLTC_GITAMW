import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowDown, ArrowUp, Download, Eye, FilePlus2, Pencil, Plus, Trash2, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { downloadFromApi } from '../../lib/download.js'
import {
  CHOICE_TYPES, MAX_QUESTIONS, QUESTION_TYPES, blankQuestion, builderProblem, formatAnswer, moveItem,
  questionOptions, savePayload,
} from '../../lib/feedbackForm.js'
import '../../eventPortal.css'
import StatusBadge from '../StatusBadge.jsx'

function dateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

// The lead's feedback panel for one event. `basePath` is the event's feedback endpoint,
// e.g. /api/bootcamps/3/feedback/. Everything shown here comes from the server.
export default function FeedbackManager({ basePath, eventTitle, participantsLabel = 'Participants', exportName = 'feedback.csv' }) {
  const [form, setForm] = useState(undefined)
  const [table, setTable] = useState(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [builder, setBuilder] = useState(null)
  const [detail, setDetail] = useState(null)
  const [filters, setFilters] = useState({ status: 'all', search: '', team: '', ordering: '-submitted_at' })
  const filtersRef = useRef(filters)
  filtersRef.current = filters

  const load = useCallback(async () => {
    setError('')
    try {
      const current = filtersRef.current
      const query = new URLSearchParams({ status: current.status, ordering: current.ordering })
      if (current.team) query.set('team', current.team)
      if (current.search.trim()) query.set('search', current.search.trim())
      const [nextForm, nextTable] = await Promise.all([
        portalApi(basePath),
        portalApi(`${basePath}responses/?${query.toString()}`),
      ])
      setForm(nextForm)
      setTable(nextTable)
    } catch (loadError) {
      setError(loadError.message || 'Feedback could not be loaded.')
    } finally {
      setLoading(false)
    }
  }, [basePath])

  useEffect(() => {
    setLoading(true)
    setForm(undefined)
    setTable(null)
    load()
  }, [load])

  useEffect(() => {
    if (loading) return undefined
    const timer = setTimeout(load, 250)
    return () => clearTimeout(timer)
  }, [filters]) // eslint-disable-line react-hooks/exhaustive-deps

  async function act(action, message) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await action()
      await load()
      if (message) setNotice(message)
      return true
    } catch (actionError) {
      setError(actionError.message || 'The request could not be completed.')
      return false
    } finally {
      setBusy(false)
    }
  }

  const post = (path) => portalApi(`${basePath}${path}`, { method: 'POST', body: JSON.stringify({}) })

  async function saveBuilder(publishAfter) {
    const problem = builderProblem(builder)
    if (problem) {
      setError(problem)
      return
    }
    const ok = await act(async () => {
      await portalApi(basePath, { method: 'PATCH', body: JSON.stringify(savePayload(builder)) })
      if (publishAfter) await post('publish/')
    }, publishAfter ? 'Feedback form saved and published.' : 'Feedback form saved.')
    if (ok) setBuilder(null)
  }

  async function openResponse(row) {
    setError('')
    try {
      setDetail(await portalApi(`${basePath}responses/${row.response_id}/`))
    } catch (detailError) {
      setError(detailError.message || 'This response could not be opened.')
    }
  }

  const updateQuestion = (index, changes) => setBuilder((current) => ({
    ...current,
    questions: current.questions.map((question, itemIndex) => (itemIndex === index ? { ...question, ...changes } : question)),
  }))

  if (loading) return <div className="ep-section"><p className="ep-muted">Loading feedback…</p></div>

  return (
    <div className="ep-stack">
      {(error || notice) && (
        <div className={`ep-alert ${error ? 'error' : 'success'}`} role="status">
          <span>{error || notice}</span>
          <button type="button" onClick={() => { setError(''); setNotice('') }} aria-label="Dismiss"><X size={14} /></button>
        </div>
      )}

      {form === null && (
        <section className="ep-section">
          <span className="portal-kicker">FEEDBACK FORM</span>
          <h3>No feedback form yet</h3>
          <p>Start from suggested questions for {eventTitle}, then edit, reorder or remove them before publishing.</p>
          <div className="ep-actions">
            <button type="button" className="portal-primary-button" disabled={busy} onClick={() => act(() => portalApi(basePath, { method: 'POST', body: JSON.stringify({}) }), 'Draft feedback form created. Review it, then publish.')}>
              <FilePlus2 size={15} /> Create feedback form
            </button>
          </div>
        </section>
      )}

      {form && (
        <>
          <section className="ep-section">
            <div className="ep-head">
              <div>
                <span className="portal-kicker">FEEDBACK FORM</span>
                <h3>{form.title}</h3>
                <p className="ep-small">{(form.questions || []).length} question{form.questions?.length === 1 ? '' : 's'} · {form.allow_resubmission ? 'Students may edit and resubmit' : 'One response per student'}{form.published_at ? ` · Published ${dateTime(form.published_at)}` : ''}</p>
              </div>
              <StatusBadge className="ep-badge" status={form.status === 'published' ? 'open' : form.status} label={form.status === 'published' ? 'Published' : undefined} />
            </div>
            <div className="ep-actions">
              <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => setBuilder({ ...form, questions: (form.questions || []).map((question) => ({ ...question, options: questionOptions(question) })) })}>
                <Pencil size={15} /> Edit form
              </button>
              {form.status === 'draft' && <button type="button" className="portal-primary-button" disabled={busy} onClick={() => act(() => post('publish/'), 'Feedback form published. Students can now open it.')}>Publish</button>}
              {form.status === 'published' && <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => act(() => post('close/'), 'Feedback form closed. No new responses will be accepted.')}>Close form</button>}
              {form.status === 'closed' && <button type="button" className="portal-primary-button" disabled={busy} onClick={() => act(() => post('reopen/'), 'Feedback form reopened.')}>Reopen</button>}
              <button type="button" className="portal-secondary-button" disabled={busy || !table?.submitted_count} onClick={() => act(() => downloadFromApi(`${basePath}responses/export/`, exportName), 'Responses exported.')}>
                <Download size={15} /> Export CSV
              </button>
            </div>
            <div className="ep-stats">
              <article className="ep-stat"><span>{participantsLabel}</span><strong>{table?.total_registrations || 0}</strong></article>
              <article className="ep-stat"><span>Responses</span><strong>{table?.submitted_count || 0}</strong></article>
              <article className="ep-stat"><span>Pending</span><strong>{table?.pending_count || 0}</strong></article>
              <article className="ep-stat gold"><span>Response rate</span><strong>{table?.response_rate || 0}%</strong></article>
            </div>
          </section>

          {table?.analytics?.length > 0 && (
            <section className="ep-section">
              <span className="portal-kicker">RESPONSE INSIGHTS</span>
              <div className="ep-card-grid">
                {table.analytics.map((item, index) => {
                  const max = Math.max(1, ...item.distribution.map((entry) => entry.count))
                  return (
                    <article key={`${item.question}-${index}`} className="ep-builder-question">
                      <strong>{item.question}</strong>
                      <span className="ep-small">{item.responses} response{item.responses === 1 ? '' : 's'}{item.average_rating != null ? ` · Average ${item.average_rating}/5` : ''}</span>
                      {item.distribution.length > 0 && (
                        <div className="ep-bars">{item.distribution.map((entry) => (
                          <div key={entry.label}><span>{entry.label}</span><div><i style={{ width: `${(entry.count / max) * 100}%` }} /></div><b>{entry.count}</b></div>
                        ))}</div>
                      )}
                    </article>
                  )
                })}
              </div>
            </section>
          )}

          <section className="ep-section">
            <div className="ep-head"><div><span className="portal-kicker">STUDENT RESPONSES</span><h4>Who has responded</h4></div></div>
            <div className="ep-filters">
              <input type="search" value={filters.search} onChange={(event) => setFilters((current) => ({ ...current, search: event.target.value }))} placeholder="Search name or roll number" aria-label="Search responses" />
              <select value={filters.status} onChange={(event) => setFilters((current) => ({ ...current, status: event.target.value }))} aria-label="Filter by status">
                <option value="all">All students</option><option value="submitted">Submitted</option><option value="pending">Pending</option>
              </select>
              {table?.teams?.length > 0 && (
                <select value={filters.team} onChange={(event) => setFilters((current) => ({ ...current, team: event.target.value }))} aria-label={`Filter by ${table.group_label}`}>
                  <option value="">All {(table.group_label || 'group').toLowerCase()}s</option>
                  {table.teams.map((team) => <option key={team} value={team}>{team}</option>)}
                </select>
              )}
              <select value={filters.ordering} onChange={(event) => setFilters((current) => ({ ...current, ordering: event.target.value }))} aria-label="Sort responses">
                <option value="-submitted_at">Newest first</option><option value="submitted_at">Oldest first</option>
              </select>
            </div>
            {table?.results?.length ? (
              <div className="ep-table-wrap">
                <table className="ep-table">
                  <thead><tr><th>Student</th><th>{table.group_label || 'Group'}</th><th>Status</th><th>Submitted</th><th>Response</th></tr></thead>
                  <tbody>{table.results.map((row) => (
                    <tr key={row.student_id}>
                      <td><strong>{row.student_name}</strong><small>{row.roll_number}</small></td>
                      <td>{row.team_name || '—'}</td>
                      <td><StatusBadge className="ep-badge" status={row.status} /></td>
                      <td>{row.submitted_at ? dateTime(row.submitted_at) : '—'}{row.updated_at && <small>Edited {dateTime(row.updated_at)}</small>}</td>
                      <td><button type="button" className="portal-small-button" disabled={!row.response_id} onClick={() => openResponse(row)}><Eye size={13} /> View response</button></td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <div className="portal-empty"><strong>No matching students</strong><p>{participantsLabel} appear here, including those who have not responded yet.</p></div>}
          </section>
        </>
      )}

      {builder && (
        <div className="ep-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) setBuilder(null) }}>
          <section className="ep-modal wide" role="dialog" aria-modal="true" aria-label="Edit feedback form">
            <div className="ep-modal-head">
              <div><span className="portal-kicker">FORM BUILDER</span><h2>Edit feedback form</h2></div>
              <button type="button" className="ep-icon-button" onClick={() => setBuilder(null)} aria-label="Close"><X size={17} /></button>
            </div>
            {builder.status === 'published' && <div className="ep-alert warning"><span>This form is live. Changes apply to new responses; answers already submitted keep the question they answered.</span></div>}
            {error && <div className="ep-alert error" role="alert"><span>{error}</span></div>}
            <label className="ep-field">Form title<input value={builder.title} maxLength={180} onChange={(event) => setBuilder({ ...builder, title: event.target.value })} /></label>
            <label className="ep-field">Message shown to students<textarea rows={2} maxLength={500} value={builder.welcome_message || ''} onChange={(event) => setBuilder({ ...builder, welcome_message: event.target.value })} /></label>
            <label className="ep-check"><input type="checkbox" checked={Boolean(builder.allow_resubmission)} onChange={(event) => setBuilder({ ...builder, allow_resubmission: event.target.checked })} /> Let students edit and resubmit their response</label>
            {builder.questions.map((question, index) => (
              <article className="ep-builder-question" key={question.id || `new-${index}`}>
                <div className="ep-builder-question-top">
                  <strong>Question {index + 1}</strong>
                  <div className="ep-actions">
                    <button type="button" className="portal-small-button" disabled={index === 0} onClick={() => setBuilder({ ...builder, questions: moveItem(builder.questions, index, index - 1) })} aria-label="Move up"><ArrowUp size={13} /></button>
                    <button type="button" className="portal-small-button" disabled={index === builder.questions.length - 1} onClick={() => setBuilder({ ...builder, questions: moveItem(builder.questions, index, index + 1) })} aria-label="Move down"><ArrowDown size={13} /></button>
                    <button type="button" className="portal-small-button" onClick={() => setBuilder({ ...builder, questions: builder.questions.filter((_, itemIndex) => itemIndex !== index) })}><Trash2 size={13} /> Delete</button>
                  </div>
                </div>
                <label className="ep-field">Question<input value={question.text} maxLength={500} onChange={(event) => updateQuestion(index, { text: event.target.value })} /></label>
                <div className="ep-grid-2">
                  <label className="ep-field">Answer type
                    <select value={question.answer_type} onChange={(event) => updateQuestion(index, { answer_type: event.target.value, options: CHOICE_TYPES.includes(event.target.value) ? questionOptions(question) : [] })}>
                      {QUESTION_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  </label>
                  {CHOICE_TYPES.includes(question.answer_type) && (
                    <label className="ep-field">Options (one per line)
                      <textarea rows={3} value={questionOptions(question).join('\n')} onChange={(event) => updateQuestion(index, { options: event.target.value.split('\n') })} />
                    </label>
                  )}
                </div>
                <label className="ep-check"><input type="checkbox" checked={Boolean(question.is_required)} onChange={(event) => updateQuestion(index, { is_required: event.target.checked })} /> Required</label>
              </article>
            ))}
            <div className="ep-actions">
              <button type="button" className="portal-secondary-button" disabled={builder.questions.length >= MAX_QUESTIONS} onClick={() => setBuilder({ ...builder, questions: [...builder.questions, blankQuestion()] })}><Plus size={15} /> Add question</button>
            </div>
            <div className="ep-actions" style={{ justifyContent: 'flex-end' }}>
              <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => setBuilder(null)}>Cancel</button>
              <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => saveBuilder(false)}>{busy ? 'Saving…' : 'Save'}</button>
              {builder.status !== 'published' && <button type="button" className="portal-primary-button" disabled={busy} onClick={() => saveBuilder(true)}>Save and publish</button>}
            </div>
          </section>
        </div>
      )}

      {detail && (
        <div className="ep-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setDetail(null) }}>
          <section className="ep-modal" role="dialog" aria-modal="true" aria-label="Student response">
            <div className="ep-modal-head">
              <div>
                <span className="portal-kicker">STUDENT RESPONSE</span>
                <h2>{detail.student_name}</h2>
                <p className="ep-small">{detail.roll_number}{detail.team_name ? ` · ${detail.team_name}` : ''} · Submitted {dateTime(detail.submitted_at)}{detail.updated_at ? ` · Edited ${dateTime(detail.updated_at)}` : ''}</p>
              </div>
              <button type="button" className="ep-icon-button" onClick={() => setDetail(null)} aria-label="Close"><X size={17} /></button>
            </div>
            <div className="ep-answer-list">
              {detail.answers.map((answer, index) => (
                <article key={`${answer.question_id}-${index}`}><strong>{index + 1}. {answer.question_text}</strong><p>{formatAnswer(answer.value)}</p></article>
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
