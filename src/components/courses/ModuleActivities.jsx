import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft, CircleCheck, CircleDashed, ClipboardList, Clock3, FileText, ListChecks, RefreshCw, TriangleAlert } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import StatusBadge from '../StatusBadge.jsx'
import { MaterialRow } from './CourseCurriculum.jsx'
import { StudentTaskCard } from './CourseTasks.jsx'
import { StudentTestCard, TestReview, TestRunner } from './CourseTests.jsx'
import {
  ACTIVITY_STATUSES, EmptyPanel, MODULE_STATUSES, ProgressBar, dateLabel, moduleBadgeStatus, useCourseAction, useCourseData, useRefreshOnReturn,
} from './courseUtils.jsx'

const ITEM_ICONS = { task: ListChecks, test: ClipboardList }

function itemIcon(item) {
  if (item.done) return CircleCheck
  if (item.status === 'revision_required' || item.status === 'missed') return TriangleAlert
  if (item.status === 'in_progress') return Clock3
  return CircleDashed
}

function RequirementList({ items }) {
  return (
    <ul className="module-requirements">
      {items.map((item) => {
        const Icon = itemIcon(item)
        const Kind = ITEM_ICONS[item.kind]
        return (
          <li key={`${item.kind}-${item.id}`} className={item.done ? 'is-done' : ''}>
            <Icon size={16} className="module-requirement-mark" aria-hidden="true" />
            <span className="module-requirement-copy">
              <strong><Kind size={13} aria-hidden="true" /> {item.title}</strong>
              <small>
                {item.kind === 'task' ? 'Task' : 'Test'}
                {item.due_at && ` · ${item.kind === 'task' ? 'due' : 'closes'} ${dateLabel(item.due_at)}`}
                {item.score !== null && item.score !== undefined && ` · ${item.score} / ${item.max_score}`}
              </small>
            </span>
            <StatusBadge className="course-tag" status={item.status} label={ACTIVITY_STATUSES[item.status] || item.status} />
          </li>
        )
      })}
    </ul>
  )
}

/** Summary of a module's verified progress: counts, bar, status and what is still missing. */
export function ModuleSummary({ progress, title, kicker = 'MODULE PROGRESS' }) {
  const percent = progress.required_total ? (100 * progress.completed_count) / progress.required_total : 0
  return (
    <div className="module-summary">
      <div className="module-summary-head">
        <div><span className="portal-kicker">{kicker}</span><h3>{title}</h3></div>
        <StatusBadge className="course-tag" status={moduleBadgeStatus(progress.status)} label={MODULE_STATUSES[progress.status]} />
      </div>
      <dl className="module-summary-stats">
        <div><dt>Required</dt><dd>{progress.required_total}</dd></div>
        <div><dt>Completed</dt><dd>{progress.completed_count}</dd></div>
        <div><dt>Pending</dt><dd>{progress.pending_count}</dd></div>
        <div><dt>Tasks · tests</dt><dd>{progress.task_total} · {progress.test_total}</dd></div>
      </dl>
      {progress.required_total > 0 && <ProgressBar value={percent} label="Required activities completed" />}
      {progress.status === 'completed' && progress.completed_at && <p className="module-summary-note is-done"><CircleCheck size={15} /> Completed {dateLabel(progress.completed_at)}</p>}
      {progress.status === 'no_activities' && <p className="module-summary-note"><CircleDashed size={15} /> {progress.message}</p>}
      {progress.status === 'submission_pending' && <p className="module-summary-note is-warning"><TriangleAlert size={15} /> Your Lead asked for changes. Resubmit the marked task to complete this module.</p>}
      {progress.status !== 'completed' && progress.remaining?.length > 0 && progress.status !== 'submission_pending' && (
        <p className="module-summary-note">Still to do: {progress.remaining.join(', ')}</p>
      )}
    </div>
  )
}

export default function ModuleActivities({ course, moduleId, notify, onSelectModule, onBack }) {
  const data = useCourseData(`/api/course-modules/${moduleId}/activities/`)
  const modules = useCourseData(`/api/courses/${course.id}/modules/`)
  const [busy, run] = useCourseAction(notify)
  const [openTask, setOpenTask] = useState(null)
  const [activeTest, setActiveTest] = useState(null)
  const [reviewing, setReviewing] = useState(null)
  const { reload } = data
  const reloadModules = modules.reload
  useRefreshOnReturn(useCallback(() => { reload({ quiet: true }) }, [reload]), !activeTest)
  const statusRef = useRef(null)
  useEffect(() => { statusRef.current = data.data?.progress?.status ?? null }, [data.data])

  // Reload after every action: the server recalculates completion and reports the new status.
  const refresh = useCallback(async (message) => {
    const before = statusRef.current
    const next = await reload({ quiet: true })
    const after = next?.progress?.status
    if (after === 'completed' && before !== 'completed') notify.success(`${message ? `${message} ` : ''}Module completed. Well done!`)
    else if (message) notify.success(message)
    reloadModules({ quiet: true })
  }, [reload, reloadModules, notify])

  const startTest = async (test) => {
    if (!test.attempt && !window.confirm(`Start "${test.title}"? You will have ${test.duration_minutes} minutes and the timer cannot be paused.`)) return
    const result = await run(() => portalApi(`/api/course-tests/${test.id}/start/`, { method: 'POST' }))
    if (!result.ok) return
    if (result.result.attempt?.status === 'in_progress') setActiveTest(result.result)
    else refresh('This test was already submitted.')
  }
  const testFinished = useCallback((result, message) => {
    setActiveTest(null)
    const score = result?.attempt?.status === 'submitted' ? ` Score: ${result.attempt.score} / ${result.attempt.max_score}.` : ''
    refresh(`${message}${score}`)
  }, [refresh])
  const exitTest = useCallback(() => { setActiveTest(null); reload({ quiet: true }) }, [reload])

  if (activeTest) return <TestRunner test={activeTest} notify={notify} onExit={exitTest} onFinished={testFinished} />
  if (reviewing) return <TestReview test={reviewing} onBack={() => setReviewing(null)} />
  if (data.loading) return <div className="portal-loading-inline">Loading module activities…</div>
  if (data.error) return <EmptyPanel title="Module unavailable" detail={data.error} />

  const { module, progress, tasks, tests, materials } = data.data
  const moduleList = modules.data || []
  return (
    <div className="course-panel-stack module-activities">
      <div className="module-activities-bar">
        <button type="button" className="portal-secondary-button" onClick={onBack}><ArrowLeft size={15} /> Back to curriculum</button>
        <label className="module-picker">
          <span>Module</span>
          <select value={moduleId} onChange={(event) => onSelectModule(Number(event.target.value))}>
            {moduleList.map((item, index) => <option key={item.id} value={item.id}>Module {index + 1} · {item.title}</option>)}
          </select>
        </label>
        <button type="button" className="portal-small-button" onClick={() => refresh()} aria-label="Refresh progress"><RefreshCw size={14} /> Refresh</button>
      </div>

      <section className="course-section">
        <ModuleSummary progress={progress} title={`Module ${module.position} · ${module.title}`} kicker="MODULE TASKS & TESTS" />
        {module.summary && <p className="course-muted module-summary-copy">{module.summary}</p>}
        {progress.items.length > 0 && <RequirementList items={progress.items} />}
      </section>

      {tasks.length > 0 && (
        <section className="course-section">
          <div className="course-section-heading"><div><span className="portal-kicker">TASKS</span><h3>Submit your work</h3><p>Open a task to read its instructions, upload your work and see your Lead&apos;s feedback.</p></div></div>
          <div className="course-list">
            {tasks.map((task) => (
              <StudentTaskCard
                key={task.id}
                task={task}
                notify={notify}
                open={openTask === task.id}
                onToggle={() => setOpenTask(openTask === task.id ? null : task.id)}
                onSubmitted={(message) => refresh(message)}
              />
            ))}
          </div>
        </section>
      )}

      {tests.length > 0 && (
        <section className="course-section">
          <div className="course-section-heading"><div><span className="portal-kicker">TESTS</span><h3>Quizzes and tests</h3><p>Each test has one timed attempt. Answers save automatically while you work.</p></div></div>
          <div className="course-card-grid">
            {tests.map((test) => <StudentTestCard key={test.id} test={test} busy={busy} onStart={startTest} onReview={setReviewing} />)}
          </div>
        </section>
      )}

      {tasks.length === 0 && tests.length === 0 && progress.status === 'no_activities' && (
        <EmptyPanel icon={ListChecks} title="No activities yet" detail={progress.message} />
      )}

      {materials.length > 0 && (
        <section className="course-section">
          <span className="portal-kicker">REFERENCE MATERIALS</span>
          <h3><FileText size={17} /> For this module</h3>
          <ul className="course-material-list">{materials.map((material) => <MaterialRow key={material.id} material={material} />)}</ul>
        </section>
      )}
    </div>
  )
}
