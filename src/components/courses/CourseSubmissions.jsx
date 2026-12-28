import { useMemo, useState } from 'react'
import { ArrowLeft, ClipboardList, Eye, ListChecks, RefreshCw, Search, UsersRound } from 'lucide-react'
import { TRACKING_FILTERS as FILTERS, TRACKING_MATCHES as MATCHES, filterCounts, submissionStatus } from '../../lib/moduleProgress.js'
import StatusBadge from '../StatusBadge.jsx'
import { ReviewCard, dueLabel } from './CourseTasks.jsx'
import { ModuleSummary } from './ModuleActivities.jsx'
import {
  EmptyPanel, MODULE_STATUSES, ProgressBar, TASK_STATES, TEST_TYPES, dateLabel, moduleBadgeStatus, useCourseData,
} from './courseUtils.jsx'

function studentLine(student) {
  return [student.roll_number || student.username, student.branch, student.year_of_study && `Year ${student.year_of_study}`].filter(Boolean).join(' · ')
}

function TestAttempt({ test }) {
  const attempt = test.attempt
  return (
    <article className="course-list-row learner-test-row">
      <div className="course-list-main">
        <div className="course-tag-row">
          <span className="course-tag tone-navy">{TEST_TYPES[test.test_type]}</span>
          {!test.is_required && test.module && <span className="course-tag tone-navy">Optional</span>}
          <StatusBadge className="course-tag" status={attempt ? attempt.status : test.state === 'closed' ? 'missed' : 'not_started'} label={attempt ? (attempt.status === 'submitted' ? 'Submitted' : 'In progress') : test.state === 'closed' ? 'Missed' : 'Not attempted'} />
        </div>
        <h4>{test.title}</h4>
        <small>
          {attempt?.submitted_at ? `Submitted ${dateLabel(attempt.submitted_at)}` : attempt ? `Started ${dateLabel(attempt.started_at)} · ${attempt.answered} of ${attempt.question_count} answered` : `Window closes ${dateLabel(test.closes_at)}`}
        </small>
      </div>
      <div className="course-list-stats">
        <span><strong>{attempt?.score ?? '—'}</strong> / {attempt?.max_score ?? test.total_marks} marks</span>
      </div>
    </article>
  )
}

function TaskRecord({ task, notify, onReviewed }) {
  if (task.submission) {
    return (
      <div className="learner-task-record">
        <p className="course-subheading">{task.title} <span>{dueLabel(task)} · {task.max_score} marks{!task.is_required && task.module ? ' · optional' : ''}</span></p>
        <ReviewCard key={`${task.submission.id}-${task.submission.evaluated_at || task.submission.submitted_at}`} submission={task.submission} task={task} notify={notify} onReviewed={onReviewed} />
      </div>
    )
  }
  return (
    <article className="course-list-row">
      <div className="course-list-main">
        <div className="course-tag-row"><StatusBadge className="course-tag" status={task.state === 'closed' ? 'missed' : 'not_submitted'} label={task.state === 'closed' ? 'Missed' : TASK_STATES.not_submitted} /></div>
        <h4>{task.title}</h4>
        <small>{dueLabel(task)} · {task.max_score} marks</small>
      </div>
    </article>
  )
}

function LearnerRecord({ course, studentId, notify, onBack, onChanged }) {
  const record = useCourseData(`/api/courses/${course.id}/learners/${studentId}/record/`)
  if (record.loading) return <div className="portal-loading-inline">Loading student record…</div>
  if (record.error) return <EmptyPanel title="Student record unavailable" detail={record.error} />
  const { student, modules, course_tasks: courseTasks, course_tests: courseTests, enrollment_status: enrollment, started_at: startedAt } = record.data
  const reviewed = () => { record.reload({ quiet: true }); onChanged() }
  const withActivities = modules.filter((module) => module.tasks.length || module.tests.length)
  return (
    <div className="course-panel-stack">
      <section className="course-section">
        <div className="course-section-heading">
          <div>
            <span className="portal-kicker">STUDENT RECORD</span>
            <h3>{student.full_name}</h3>
            <p>{studentLine(student)} · {enrollment === 'not_started' ? 'Has not opened the course yet' : `Started ${dateLabel(startedAt)}`}</p>
          </div>
          <button type="button" className="portal-secondary-button" onClick={onBack}><ArrowLeft size={15} /> All students</button>
        </div>
        <ul className="learner-module-strip">
          {modules.map((module) => (
            <li key={module.id}>
              <span>Module {module.position}</span>
              <StatusBadge className="course-tag" status={moduleBadgeStatus(module.progress?.status || 'no_activities')} label={MODULE_STATUSES[module.progress?.status || 'no_activities']} />
            </li>
          ))}
        </ul>
      </section>
      {withActivities.length === 0 && courseTasks.length === 0 && courseTests.length === 0 && (
        <EmptyPanel icon={ListChecks} title="No activities assigned" detail="Publish tasks or tests and link them to modules to track this student's progress." />
      )}
      {withActivities.map((module) => (
        <section className="course-section" key={module.id}>
          {module.progress && <ModuleSummary progress={module.progress} title={`Module ${module.position} · ${module.title}`} kicker="MODULE" />}
          <div className="course-list learner-activity-list">
            {module.tasks.map((task) => <TaskRecord key={`task-${task.id}`} task={task} notify={notify} onReviewed={reviewed} />)}
            {module.tests.map((test) => <TestAttempt key={`test-${test.id}`} test={test} />)}
          </div>
        </section>
      ))}
      {(courseTasks.length > 0 || courseTests.length > 0) && (
        <section className="course-section">
          <span className="portal-kicker">COURSE-WIDE</span>
          <h3>Activities not linked to a module</h3>
          <div className="course-list learner-activity-list">
            {courseTasks.map((task) => <TaskRecord key={`task-${task.id}`} task={task} notify={notify} onReviewed={reviewed} />)}
            {courseTests.map((test) => <TestAttempt key={`test-${test.id}`} test={test} />)}
          </div>
        </section>
      )}
    </div>
  )
}

export default function CourseSubmissions({ course, notify }) {
  const [moduleId, setModuleId] = useState(null)
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [studentId, setStudentId] = useState(null)
  const tracking = useCourseData(`/api/courses/${course.id}/submission-tracking/${moduleId ? `?module=${moduleId}` : ''}`)
  const data = tracking.data
  const rows = useMemo(() => data?.rows || [], [data])
  const counts = useMemo(() => filterCounts(rows), [rows])

  if (studentId) {
    return <LearnerRecord course={course} studentId={studentId} notify={notify} onBack={() => setStudentId(null)} onChanged={() => tracking.reload({ quiet: true })} />
  }
  if (tracking.loading && !data) return <div className="portal-loading-inline">Loading student progress…</div>
  if (tracking.error) return <EmptyPanel title="Student progress unavailable" detail={tracking.error} />

  const selected = data.modules.find((module) => module.id === data.module)
  const needle = search.trim().toLowerCase()
  const shown = rows.filter(MATCHES[filter]).filter((row) => !needle || [row.student.full_name, row.student.roll_number, row.student.username].some((value) => String(value || '').toLowerCase().includes(needle)))
  return (
    <div className="course-panel-stack">
      <section className="course-section">
        <div className="course-section-heading">
          <div><span className="portal-kicker">STUDENT PROGRESS &amp; SUBMISSIONS</span><h3>Module-wise progress</h3><p>A module is completed when every published, required task and test linked to it is done. Open a student to see their work and review it.</p></div>
          <button type="button" className="portal-small-button" onClick={() => tracking.reload({ quiet: true })}><RefreshCw size={14} /> Refresh</button>
        </div>
        <div className="hackathon-overview-stats">
          <article><span><UsersRound size={13} aria-hidden="true" /> Assigned learners</span><strong>{data.summary.learners}</strong></article>
          <article><span><Eye size={13} aria-hidden="true" /> Started the course</span><strong>{data.summary.started}</strong></article>
          <article><span><ListChecks size={13} aria-hidden="true" /> Modules with activities</span><strong>{data.summary.modules_with_activities} / {data.summary.modules}</strong></article>
          <article><span><ClipboardList size={13} aria-hidden="true" /> Submissions to review</span><strong>{data.summary.under_review}</strong></article>
        </div>
        {data.modules.length === 0 ? <EmptyPanel icon={ListChecks} title="No modules yet" detail="Add modules in the Curriculum tab, then link tasks and tests to them." /> : (
          <ul className="tracking-module-list" aria-label="Modules">
            {data.modules.map((module) => (
              <li key={module.id}>
                <button type="button" className={module.id === data.module ? 'active' : ''} aria-pressed={module.id === data.module} onClick={() => { setModuleId(module.id); setFilter('all') }}>
                  <span className="tracking-module-title">Module {module.position} · {module.title}</span>
                  <small>{module.required_total ? `${module.task_total} task${module.task_total === 1 ? '' : 's'} · ${module.test_total} test${module.test_total === 1 ? '' : 's'}` : 'No activities yet'}</small>
                  {module.required_total > 0 && module.learners > 0 && <ProgressBar value={(100 * module.completed) / module.learners} label={`${module.completed} of ${module.learners} completed`} />}
                  {module.required_total > 0 && <small>{module.completed} of {module.learners} completed{module.under_review ? ` · ${module.under_review} to review` : ''}</small>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {selected && (
        <section className="course-section">
          <div className="course-section-heading">
            <div><span className="portal-kicker">MODULE {selected.position}</span><h3>{selected.title}</h3><p>{selected.required_total ? `${selected.required_total} required activit${selected.required_total === 1 ? 'y' : 'ies'} · ${selected.completed} completed · ${selected.in_progress + selected.submission_pending} in progress · ${selected.not_started} not started` : 'No published, required activities are linked to this module yet.'}</p></div>
            <label className="portal-search tracking-search"><Search size={16} aria-hidden="true" /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search students" aria-label="Search students" /></label>
          </div>
          <div className="hackathon-workspace-tabs course-subtabs" role="tablist" aria-label="Filter students">
            {FILTERS.map(([key, label]) => (
              <button type="button" role="tab" key={key} aria-selected={filter === key} className={filter === key ? 'active' : ''} onClick={() => setFilter(key)}>{label} <span>{counts[key]}</span></button>
            ))}
          </div>
          {shown.length === 0 ? <EmptyPanel title="No students here" detail={rows.length ? 'No students match this filter.' : 'No students are assigned to this course yet.'} /> : (
            <div className="course-table-wrap">
              <table className="course-table tracking-table">
                <thead><tr><th>Student</th><th>Module</th><th>Required</th><th>Completed</th><th>Pending</th><th>Submissions</th><th>Module status</th><th>Last activity</th><th aria-label="Actions"></th></tr></thead>
                <tbody>
                  {shown.map((row) => {
                    const [subStatus, subLabel] = submissionStatus(row)
                    return (
                      <tr key={row.student.id}>
                        <td><strong>{row.student.full_name}</strong><small>{studentLine(row.student)}</small></td>
                        <td>{row.module.title}</td>
                        <td>{row.required_total}</td>
                        <td>{row.completed_count}</td>
                        <td>{row.pending_count}</td>
                        <td><StatusBadge className="course-tag" status={subStatus} label={subLabel} /></td>
                        <td><StatusBadge className="course-tag" status={moduleBadgeStatus(row.module_status)} label={MODULE_STATUSES[row.module_status]} /></td>
                        <td>{row.last_activity ? dateLabel(row.last_activity) : '—'}</td>
                        <td><button type="button" className="portal-small-button" onClick={() => setStudentId(row.student.id)}>Open</button></td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  )
}
