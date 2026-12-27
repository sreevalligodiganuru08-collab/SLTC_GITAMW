import { useState } from 'react'
import { Award, CircleCheck, Circle, Download, Search, UserCog, Users } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import StatusBadge from '../StatusBadge.jsx'
import {
  EmptyPanel, ProgressBar, TASK_STATES, TEST_TYPES, cohortLabel, dateLabel, jsonBody, percentLabel, yearLabel,
  useCourseAction, useCourseData,
} from './courseUtils.jsx'

const STATUS_LABELS = { not_started: 'Not started', ongoing: 'In progress', completed: 'Completed' }

function csvCell(value) {
  let text = value === null || value === undefined ? '' : String(value)
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}` // keep spreadsheet apps from running formulas
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

function downloadCsv(course, rows) {
  const header = ['Name', 'Roll number', 'Username', 'Email', 'Branch', 'Year', 'Status', 'Completion %', 'Performance %',
    'Modules done', 'Modules total', 'Tests submitted', 'Tests total', 'Test score %', 'Tasks submitted', 'Tasks approved',
    'Tasks total', 'Task score %', 'Feedback given', 'Certificate']
  const lines = rows.map((row) => [
    row.student.full_name, row.student.roll_number, row.student.username, row.student.email, row.student.branch,
    row.student.year_of_study, STATUS_LABELS[row.status], row.completion_percent, row.performance_percent,
    row.modules_completed, row.modules_total, row.tests_submitted, row.tests_total, row.test_percent,
    row.tasks_submitted, row.tasks_approved, row.tasks_total, row.task_percent,
    row.feedback_submitted ? 'Yes' : 'No', row.certificate ? `${row.certificate.certificate_id} (${row.certificate.status})` : '',
  ])
  const csv = [header, ...lines].map((line) => line.map(csvCell).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([`﻿${csv}`], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${course.title.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '').toLowerCase() || 'course'}-progress.csv`
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/* ------------------------------------------------------------------ student */

function StudentProgress({ course }) {
  const progress = useCourseData(`/api/courses/${course.id}/progress/`)
  if (progress.loading) return <div className="portal-loading-inline">Loading your progress…</div>
  if (progress.error) return <EmptyPanel title="Progress unavailable" detail={progress.error} />
  const row = progress.data
  return (
    <div className="course-panel-stack">
      <section className="course-section course-progress-hero">
        <div>
          <span className="portal-kicker">TRACK PROGRESS</span>
          <h3>{row.completion_percent}% of the course completed</h3>
          <p>Completion counts finished modules, submitted tests and submitted tasks. Performance is the average of your test and task scores.</p>
          <ProgressBar value={row.completion_percent} label="Course completion" />
        </div>
        <StatusBadge className="course-tag" status={row.status === 'ongoing' ? 'in_progress' : row.status} label={STATUS_LABELS[row.status]} />
      </section>
      <div className="hackathon-overview-stats">
        <article><span>Performance</span><strong>{percentLabel(row.performance_percent)}</strong></article>
        <article><span>Modules done</span><strong>{row.modules_completed} / {row.modules_total}</strong></article>
        <article><span>Tests submitted</span><strong>{row.tests_submitted} / {row.tests_total}</strong></article>
        <article><span>Tasks approved</span><strong>{row.tasks_approved} / {row.tasks_total}</strong></article>
      </div>
      <div className="hackathon-overview-grid course-progress-grid">
        <section>
          <h3>Curriculum</h3>
          {row.modules.length === 0 ? <p className="course-muted">No modules yet.</p> : (
            <ul className="course-check-list">
              {row.modules.map((module) => (
                <li key={module.id} className={module.completed ? 'is-done' : ''}>
                  {module.completed ? <CircleCheck size={16} /> : <Circle size={16} />} {module.title}
                </li>
              ))}
            </ul>
          )}
        </section>
        <section>
          <h3>Tests <small>{percentLabel(row.test_percent)} average</small></h3>
          {row.tests.length === 0 ? <p className="course-muted">No tests have opened yet.</p> : (
            <ul className="course-score-list">
              {row.tests.map((test) => (
                <li key={test.id}>
                  <span><strong>{test.title}</strong><small>{TEST_TYPES[test.test_type]}</small></span>
                  <em>{test.submitted ? `${test.score} / ${test.max_score}` : new Date(test.closes_at) < new Date() ? 'Missed' : 'Not submitted'}</em>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section>
          <h3>Tasks <small>{percentLabel(row.task_percent)} average</small></h3>
          {row.tasks.length === 0 ? <p className="course-muted">No tasks yet.</p> : (
            <ul className="course-score-list">
              {row.tasks.map((task) => (
                <li key={task.id}>
                  <span><strong>{task.title}</strong><small>{task.week_number ? `Week ${task.week_number} · ` : ''}due {dateLabel(task.due_at)}</small></span>
                  <em>{task.score !== null && task.score !== undefined ? `${task.score} / ${task.max_score}` : TASK_STATES[task.status]}</em>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section>
          <h3>Wrap-up</h3>
          <ul className="course-check-list">
            <li className={row.feedback_submitted ? 'is-done' : ''}>{row.feedback_submitted ? <CircleCheck size={16} /> : <Circle size={16} />} Feedback form {row.feedback_submitted ? 'submitted' : 'pending'}</li>
            <li className={row.certificate?.status === 'published' ? 'is-done' : ''}><Award size={16} /> {row.certificate?.status === 'published' ? `Certificate issued · ${row.certificate.certificate_id}` : 'Certificate issued by your instructor after completion'}</li>
          </ul>
        </section>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ lead */

function LearnerAccessTool({ notify, onChanged }) {
  const access = useCourseData('/api/courses/access/')
  const [query, setQuery] = useState('')
  const [results, setResults] = useState(null)
  const [editing, setEditing] = useState(null)
  const [busy, run] = useCourseAction(notify)

  const search = async (event) => {
    event.preventDefault()
    const result = await run(() => portalApi(`/api/course-learners/?search=${encodeURIComponent(query.trim())}`))
    if (result.ok) setResults(result.result)
  }
  const save = async (event) => {
    event.preventDefault()
    const result = await run(() => portalApi(`/api/course-learners/${editing.id}/access/`, {
      method: 'PATCH',
      ...jsonBody({ branch: editing.branch, year_of_study: Number(editing.year_of_study), roll_number: editing.roll_number.trim() }),
    }), `Updated ${editing.full_name}'s branch and year.`)
    if (result.ok) {
      setResults((current) => current.map((item) => (item.id === result.result.id ? result.result : item)))
      setEditing(null)
      onChanged()
    }
  }

  return (
    <section className="course-section">
      <div className="course-section-heading">
        <div><span className="portal-kicker">ACCESS CONTROL</span><h3>Correct a student's branch or year</h3><p>Students confirm their branch and year once. Use this when a student picked the wrong cohort.</p></div>
      </div>
      <form className="course-search-row" onSubmit={search}>
        <label className="portal-search"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search by name, username, email or roll number" aria-label="Search students" /></label>
        <button type="submit" className="portal-secondary-button" disabled={busy}>Search</button>
      </form>
      {results && (results.length === 0 ? <p className="course-muted">No students match “{query}”.</p> : (
        <ul className="course-people-list">
          {results.map((student) => (
            <li key={student.id}>
              {editing?.id === student.id ? (
                <form className="course-access-edit" onSubmit={save}>
                  <strong>{student.full_name}</strong>
                  <select required value={editing.branch} onChange={(event) => setEditing({ ...editing, branch: event.target.value })} aria-label="Branch">
                    <option value="">Branch</option>
                    {(access.data?.branches || []).map((item) => <option key={item} value={item}>{item}</option>)}
                  </select>
                  <select required value={editing.year_of_study} onChange={(event) => setEditing({ ...editing, year_of_study: event.target.value })} aria-label="Year">
                    <option value="">Year</option>
                    {(access.data?.years || []).map((item) => <option key={item} value={item}>{yearLabel(item)}</option>)}
                  </select>
                  <input maxLength={40} value={editing.roll_number} onChange={(event) => setEditing({ ...editing, roll_number: event.target.value })} placeholder="Roll number" aria-label="Roll number" />
                  <div className="course-row-actions">
                    <button type="button" className="portal-small-button" onClick={() => setEditing(null)}>Cancel</button>
                    <button type="submit" className="portal-small-button course-small-primary" disabled={busy}>Save</button>
                  </div>
                </form>
              ) : (
                <>
                  <div><strong>{student.full_name}</strong><small>{[student.roll_number || student.username, student.email].filter(Boolean).join(' · ')}</small></div>
                  <span className={`course-tag ${student.branch ? 'tone-navy' : 'tone-muted'}`}>{student.branch ? cohortLabel(student.branch, student.year_of_study) : 'Not confirmed'}</span>
                  <button type="button" className="portal-small-button" onClick={() => setEditing({ ...student, year_of_study: student.year_of_study || '', roll_number: student.roll_number || '' })}><UserCog size={14} /> Edit</button>
                </>
              )}
            </li>
          ))}
        </ul>
      ))}
    </section>
  )
}

function LeadProgress({ course, notify }) {
  const progress = useCourseData(`/api/courses/${course.id}/progress/`)
  const [busy, run] = useCourseAction(notify)
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('all')
  const [sort, setSort] = useState('name')
  const [showAccess, setShowAccess] = useState(false)

  if (progress.loading) return <div className="portal-loading-inline">Loading student progress…</div>
  if (progress.error) return <EmptyPanel title="Progress unavailable" detail={progress.error} />

  const { summary, learners } = progress.data
  const needle = query.trim().toLowerCase()
  const rows = learners
    .filter((row) => status === 'all' || row.status === status)
    .filter((row) => !needle || [row.student.full_name, row.student.username, row.student.roll_number, row.student.email]
      .some((value) => String(value || '').toLowerCase().includes(needle)))
    .sort((a, b) => {
      if (sort === 'completion') return b.completion_percent - a.completion_percent
      if (sort === 'performance') return (b.performance_percent ?? -1) - (a.performance_percent ?? -1)
      return a.student.full_name.localeCompare(b.student.full_name)
    })

  const setLearnerStatus = async (row, value) => {
    const label = value === 'completed' ? 'completed' : 'in progress'
    if (!window.confirm(`Mark ${row.student.full_name} as ${label}?`)) return
    const result = await run(() => portalApi(`/api/courses/${course.id}/learners/${row.student.id}/status/`, { method: 'PATCH', ...jsonBody({ status: value }) }), `${row.student.full_name} marked as ${label}.`)
    if (result.ok) progress.reload({ quiet: true })
  }

  return (
    <div className="course-panel-stack">
      <section className="course-section">
        <div className="course-section-heading">
          <div><span className="portal-kicker">TRACK STUDENT PROGRESS</span><h3>Learners</h3><p>Every active student whose confirmed branch and year match this course.</p></div>
          <div className="course-row-actions">
            <button type="button" className="portal-secondary-button" onClick={() => setShowAccess((value) => !value)}><UserCog size={15} /> {showAccess ? 'Hide access tool' : 'Correct access'}</button>
            <button type="button" className="portal-secondary-button" disabled={!learners.length} onClick={() => downloadCsv(course, rows)}><Download size={15} /> Export CSV</button>
          </div>
        </div>
        <div className="hackathon-overview-stats course-stats-5">
          <article><span>Eligible learners</span><strong>{summary.learners}</strong></article>
          <article><span>Started</span><strong>{summary.started}</strong></article>
          <article><span>Completed</span><strong>{summary.completed}</strong></article>
          <article><span>Avg. completion</span><strong>{summary.average_completion}%</strong></article>
          <article><span>Avg. performance</span><strong>{percentLabel(summary.average_performance)}</strong></article>
        </div>
      </section>

      {showAccess && <LearnerAccessTool notify={notify} onChanged={() => progress.reload({ quiet: true })} />}

      <section className="course-section">
        <div className="hackathon-toolbar course-toolbar">
          <label className="portal-search"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search learners" aria-label="Search learners" /></label>
          <select className="hackathon-filter" value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Filter learners by status">
            <option value="all">All statuses</option>
            <option value="not_started">Not started</option>
            <option value="ongoing">In progress</option>
            <option value="completed">Completed</option>
          </select>
          <select className="hackathon-filter" value={sort} onChange={(event) => setSort(event.target.value)} aria-label="Sort learners">
            <option value="name">Sort by name</option>
            <option value="completion">Sort by completion</option>
            <option value="performance">Sort by performance</option>
          </select>
        </div>
        {learners.length === 0 ? (
          <EmptyPanel icon={Users} title="No eligible learners yet" detail="Students appear here after confirming a branch and year that this course is assigned to." />
        ) : rows.length === 0 ? (
          <EmptyPanel title="No learners match" detail="Try a different search or status filter." />
        ) : (
          <div className="course-table-wrap">
            <table className="course-table">
              <thead>
                <tr><th>Student</th><th>Cohort</th><th>Completion</th><th>Modules</th><th>Tests</th><th>Tasks</th><th>Performance</th><th>Feedback</th><th>Certificate</th><th>Status</th><th><span className="course-sr-only">Actions</span></th></tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.student.id}>
                    <td><strong>{row.student.full_name}</strong><small>{row.student.roll_number || row.student.username}</small></td>
                    <td>{cohortLabel(row.student.branch, row.student.year_of_study)}</td>
                    <td className="course-table-progress"><ProgressBar value={row.completion_percent} label={`${row.student.full_name} completion`} /><small>{row.completion_percent}%</small></td>
                    <td>{row.modules_completed}/{row.modules_total}</td>
                    <td>{row.tests_submitted}/{row.tests_total}<small>{percentLabel(row.test_percent)}</small></td>
                    <td>{row.tasks_submitted}/{row.tasks_total}<small>{row.tasks_approved} approved · {percentLabel(row.task_percent)}</small></td>
                    <td><strong>{percentLabel(row.performance_percent)}</strong></td>
                    <td>{row.feedback_submitted ? <CircleCheck size={16} className="course-icon-ok" aria-label="Submitted" /> : <span className="course-muted">—</span>}</td>
                    <td>{row.certificate ? <StatusBadge className="course-tag" status={row.certificate.status === 'published' ? 'issued' : 'draft'}>{row.certificate.status === 'published' ? 'Issued' : 'Draft'}</StatusBadge> : <span className="course-muted">—</span>}</td>
                    <td><StatusBadge className="course-tag" status={row.status === 'ongoing' ? 'in_progress' : row.status} label={STATUS_LABELS[row.status]} /></td>
                    <td>
                      {row.status === 'completed'
                        ? <button type="button" className="portal-small-button" disabled={busy} onClick={() => setLearnerStatus(row, 'ongoing')}>Reopen</button>
                        : <button type="button" className="portal-small-button" disabled={busy} onClick={() => setLearnerStatus(row, 'completed')}>Mark complete</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

export default function CourseProgress({ course, isLead, notify }) {
  return isLead ? <LeadProgress course={course} notify={notify} /> : <StudentProgress course={course} />
}
