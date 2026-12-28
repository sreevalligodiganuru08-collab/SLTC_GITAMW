import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft, Award, BarChart3, BookOpen, CalendarDays, CircleCheck, Circle, ClipboardList, GraduationCap, LayoutDashboard,
  ListChecks, MessageSquareQuote, MessagesSquare, Search, UsersRound, X,
} from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import CourseAccessGate from './CourseAccessGate.jsx'
import CourseCertificates from './CourseCertificates.jsx'
import CourseChat from './CourseChat.jsx'
import CourseCurriculum from './CourseCurriculum.jsx'
import CourseEditor from './CourseEditor.jsx'
import CourseFeedback from './CourseFeedback.jsx'
import CourseProgress from './CourseProgress.jsx'
import CourseSchedule from './CourseSchedule.jsx'
import CourseSubmissions from './CourseSubmissions.jsx'
import CourseTasks from './CourseTasks.jsx'
import CourseTests from './CourseTests.jsx'
import ModuleActivities from './ModuleActivities.jsx'
import { EmptyPanel, cohortLabel, courseDates, eligibilityLabel, useCourseData, yearLabel } from './courseUtils.jsx'
import '../../courses.css'
import StatusBadge from '../StatusBadge.jsx'

const STUDENT_TABS = [
  ['details', 'Course details', BookOpen],
  ['schedule', 'Schedule', CalendarDays],
  ['chat', 'Classroom chat', MessagesSquare],
  ['tests', 'Online tests', ClipboardList],
  ['tasks', 'Weekly tasks', ListChecks],
  ['progress', 'My progress', BarChart3],
  ['feedback', 'Feedback', MessageSquareQuote],
  ['certificate', 'Certificate', Award],
]
const LEAD_TABS = [
  ['overview', 'Overview', LayoutDashboard],
  ['details', 'Curriculum', BookOpen],
  ['schedule', 'Timetable', CalendarDays],
  ['chat', 'Group chat', MessagesSquare],
  ['tests', 'Online tests', ClipboardList],
  ['tasks', 'Tasks', ListChecks],
  ['progress', 'Progress', BarChart3],
  ['submissions', 'Student progress & submissions', UsersRound],
  ['feedback', 'Feedback', MessageSquareQuote],
  ['certificate', 'Certificates', Award],
]
const ENROLLMENT_LABELS = { ongoing: 'In progress', completed: 'Completed' }

function courseStatus(course, isLead) {
  if (isLead && !course.is_published) return { label: 'Unpublished', tone: 'draft' }
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const start = course.starts_on ? new Date(`${course.starts_on}T00:00:00`) : null
  const end = course.ends_on ? new Date(`${course.ends_on}T23:59:59`) : null
  if (start && start > today) return { label: 'Upcoming', tone: 'upcoming' }
  if (end && end < today) return { label: 'Ended', tone: 'completed' }
  return { label: 'Ongoing', tone: 'live' }
}

function CourseCard({ course, isLead, busy, onOpen }) {
  const status = courseStatus(course, isLead)
  const stats = course.stats || {}
  return (
    <article className={`hackathon-listing-card course-listing-card${isLead ? ' hackathon-lead-listing-card' : ''}`}>
      <div className="hackathon-listing-banner-wrap">
        {course.banner_download
          ? <img className="hackathon-listing-banner" src={course.banner_download} alt={`${course.title} banner`} />
          : <div className="hackathon-listing-banner hackathon-listing-banner-placeholder">SLTC COURSE</div>}
        <StatusBadge tone={status.tone} label={status.label} />
      </div>
      <div className="hackathon-listing-copy">
        <h2>{course.title}</h2>
        <p className="hackathon-listing-description">{course.short_description || course.description}</p>
        <div className="hackathon-listing-dates">
          <span><strong>Course dates</strong>{courseDates(course)}</span>
          <span><strong>{isLead ? 'Assigned to' : 'Instructor'}</strong>{isLead ? eligibilityLabel(course) : course.instructor_detail?.full_name || 'SLTC Lead'}</span>
        </div>
        <div className="hackathon-listing-stats">
          {isLead
            ? <><span><strong>{stats.learners ?? 0}</strong> learners</span><span><strong>{stats.modules ?? 0}</strong> modules</span><span><strong>{stats.tests ?? 0}</strong> tests</span></>
            : <><span><strong>{stats.modules ?? 0}</strong> modules</span><span><strong>{stats.tests ?? 0}</strong> tests</span><span><strong>{stats.tasks ?? 0}</strong> tasks</span></>}
        </div>
        {!isLead && course.enrollment && <span className="course-card-progress">{ENROLLMENT_LABELS[course.enrollment.status]}</span>}
        <button type="button" className="portal-primary-button" disabled={busy} onClick={() => onOpen(course)}>
          {isLead ? 'View / Manage' : course.enrollment ? 'Continue course' : 'Open course'}
        </button>
      </div>
    </article>
  )
}

function SetupChecklist({ course, onJump }) {
  const stats = course.stats || {}
  const items = [
    ['Course details and description', Boolean(course.description), null],
    ['Branch & year eligibility set', course.eligible_branches.length > 0 || course.eligible_years.length > 0, null, 'Open to every branch and year — edit the course to restrict it.'],
    ['Course instructor assigned', Boolean(course.instructor), null],
    ['Curriculum modules added', stats.modules > 0, 'details'],
    ['Learning materials uploaded', stats.materials > 0, 'details'],
    ['Timetable published', course.timetable_published, 'schedule'],
    ['Online tests created', stats.tests > 0, 'tests'],
    ['Weekly tasks created', stats.tasks > 0, 'tasks'],
    ['Course published to students', course.is_published, null],
  ]
  const done = items.filter(([, ok]) => ok).length
  return (
    <section>
      <h3>Setup checklist <small>{done} / {items.length}</small></h3>
      <ul className="course-check-list course-setup-list">
        {items.map(([label, ok, tab, hint]) => (
          <li key={label} className={ok ? 'is-done' : ''}>
            {ok ? <CircleCheck size={16} /> : <Circle size={16} />}
            <span>{label}{!ok && hint && <small>{hint}</small>}</span>
            {!ok && tab && <button type="button" className="portal-small-button" onClick={() => onJump(tab)}>Set up</button>}
          </li>
        ))}
      </ul>
    </section>
  )
}

function LeadOverview({ course, onJump }) {
  const stats = course.stats || {}
  return (
    <div className="course-panel-stack">
      <div className="hackathon-overview-stats course-stats-6">
        <article><span>Eligible learners</span><strong>{stats.learners ?? 0}</strong></article>
        <article><span>Started</span><strong>{stats.started ?? 0}</strong></article>
        <article><span>Modules</span><strong>{stats.modules ?? 0}</strong></article>
        <article><span>Weekly classes</span><strong>{stats.classes ?? 0}</strong></article>
        <article><span>Tests</span><strong>{stats.tests ?? 0}</strong></article>
        <article><span>Tasks</span><strong>{stats.tasks ?? 0}</strong></article>
      </div>
      <div className="hackathon-overview-grid">
        <SetupChecklist course={course} onJump={onJump} />
        <section>
          <h3>Assignment</h3>
          <dl className="course-facts course-facts-stacked">
            <div><dt>Branches</dt><dd>{course.eligible_branches.length ? course.eligible_branches.join(', ') : 'All branches'}</dd></div>
            <div><dt>Years</dt><dd>{course.eligible_years.length ? course.eligible_years.map(yearLabel).join(', ') : 'All years'}</dd></div>
            <div><dt>Instructor</dt><dd>{course.instructor_detail?.full_name || 'Not assigned'}</dd></div>
            <div><dt>Dates</dt><dd>{courseDates(course)}</dd></div>
            <div><dt>Classroom chat</dt><dd>{course.chat_locked ? 'Paused' : 'Open'}</dd></div>
          </dl>
          <p className="course-muted">Students only see this course after confirming a branch and year that match. Use Progress → Correct access to fix a student's cohort.</p>
        </section>
      </div>
    </div>
  )
}

export default function CourseWorkspace({ courses, isLead, user, onReload, focusCourseId, onFocusHandled }) {
  const [alert, setAlert] = useState(null)
  const notify = useMemo(() => ({
    success: (message) => setAlert({ tone: 'success', message }),
    error: (message) => setAlert({ tone: 'error', message }),
    clear: () => setAlert(null),
  }), [])
  const access = useCourseData(isLead ? null : '/api/courses/access/')
  const [openId, setOpenId] = useState(null)
  const [tab, setTab] = useState(isLead ? 'overview' : 'details')
  // The module a student opened from the curriculum; the Tasks tab then shows only its activities.
  const [moduleFocus, setModuleFocus] = useState(null)
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('All')
  const detail = useCourseData(openId ? `/api/courses/${openId}/` : null)
  const course = detail.data && String(detail.data.id) === String(openId) ? detail.data : null
  const { reload: reloadDetail, setData: setDetail } = detail

  const openCourse = useCallback(async (target) => {
    notify.clear()
    if (!isLead) {
      setBusy(true)
      try {
        await portalApi(`/api/courses/${target.id}/enroll/`, { method: 'POST' })
      } catch (openError) {
        notify.error(openError.message || 'This course could not be opened.')
        setBusy(false)
        return
      }
      setBusy(false)
    }
    setEditing(false)
    setModuleFocus(null)
    setTab(isLead ? 'overview' : 'details')
    setOpenId(target.id)
    window.scrollTo?.({ top: 0, behavior: 'smooth' })
  }, [isLead, notify])

  useEffect(() => {
    if (!focusCourseId) return
    setEditing(false)
    setModuleFocus(null)
    setTab(isLead ? 'overview' : 'details')
    setOpenId(focusCourseId)
    onFocusHandled?.()
  }, [focusCourseId, isLead, onFocusHandled])

  const openModule = useCallback((moduleId) => {
    setModuleFocus(moduleId)
    setTab('tasks')
    notify.clear()
    window.scrollTo?.({ top: 0, behavior: 'smooth' })
  }, [notify])

  const closeCourse = () => { setOpenId(null); setEditing(false); notify.clear(); onReload?.() }
  const courseChanged = useCallback((updated) => {
    if (updated?.id) setDetail(updated)
    else reloadDetail({ quiet: true })
  }, [reloadDetail, setDetail])

  const runCourseAction = async (action, message, after) => {
    setBusy(true)
    notify.clear()
    try {
      const result = await action()
      after?.(result)
      notify.success(message)
      onReload?.()
    } catch (actionError) {
      notify.error(actionError.message || 'The request could not be completed.')
    } finally {
      setBusy(false)
    }
  }
  const togglePublish = () => {
    const publish = !course.is_published
    if (publish && !window.confirm(`Publish "${course.title}"? Students in ${eligibilityLabel(course)} will be able to open it.`)) return
    runCourseAction(
      () => portalApi(`/api/courses/${course.id}/`, { method: 'PATCH', body: JSON.stringify({ is_published: publish }) }),
      publish ? 'Course published for eligible students.' : 'Course unpublished. Students can no longer open it.',
      (result) => setDetail(result),
    )
  }
  const deleteCourse = () => {
    if (!window.confirm(`Delete "${course.title}"? Its curriculum, materials, timetable, chat, tests, tasks, submissions and feedback will be removed permanently. Issued certificates stay valid.`)) return
    runCourseAction(
      () => portalApi(`/api/courses/${course.id}/`, { method: 'DELETE' }),
      'Course deleted.',
      () => { setOpenId(null); setEditing(false) },
    )
  }

  const alertBox = alert && (
    <div className={`portal-alert ${alert.tone === 'error' ? 'portal-alert-error' : 'portal-alert-success'}`} role="status">
      <span>{alert.message}</span>
      <button type="button" onClick={notify.clear} aria-label="Dismiss message"><X size={15} /></button>
    </div>
  )

  // ---------------------------------------------------------------- access gate (students)
  if (!isLead) {
    if (access.loading) return <section className="hackathon-workspace course-workspace"><div className="portal-loading-inline">Checking your course access…</div></section>
    if (access.error) return <section className="hackathon-workspace course-workspace"><EmptyPanel title="Courses unavailable" detail={access.error} /></section>
    if (!access.data?.profile?.is_confirmed) {
      return (
        <section className="hackathon-workspace course-workspace">
          {alertBox}
          <CourseAccessGate access={access.data} onConfirmed={(result) => { access.setData(result); notify.success(`Confirmed: ${cohortLabel(result.profile.branch, result.profile.year_of_study)}. Your courses are ready.`); onReload?.() }} />
        </section>
      )
    }
  }

  // ---------------------------------------------------------------- course view
  if (openId) {
    if (!course) {
      return (
        <section className="hackathon-workspace course-workspace">
          <button type="button" className="portal-secondary-button hackathon-management-back" onClick={closeCourse}><ArrowLeft size={16} /> Back to Courses</button>
          {detail.error ? <EmptyPanel title="Course unavailable" detail={detail.error} /> : <div className="portal-loading-inline">Opening course…</div>}
        </section>
      )
    }
    const status = courseStatus(course, isLead)
    const stats = course.stats || {}
    const tabs = isLead ? LEAD_TABS : STUDENT_TABS
    const shared = { course, isLead, user, notify, onCourseChanged: courseChanged }
    return (
      <section className="hackathon-workspace course-workspace">
        <button type="button" className="portal-secondary-button hackathon-management-back" onClick={closeCourse}><ArrowLeft size={16} /> Back to Courses</button>
        <header className="hackathon-management-header">
          {course.banner_download
            ? <img className="hackathon-management-banner" src={course.banner_download} alt={`${course.title} banner`} />
            : <div className="hackathon-management-banner hackathon-management-banner-placeholder">SLTC COURSE</div>}
          <div className="hackathon-management-content">
            <div className="hackathon-management-summary">
              <div className="hackathon-management-title">
                <span className="portal-kicker">{isLead ? 'COURSE MANAGEMENT' : 'SLTC COURSE'}</span>
                <h2>{course.title}</h2>
                <StatusBadge tone={status.tone} label={status.label} />
                {(course.short_description || course.description) && <p>{course.short_description || course.description}</p>}
              </div>
              <div className="hackathon-management-facts">
                {isLead
                  ? <><span><strong>{stats.learners ?? 0}</strong><small>Eligible learners</small></span><span><strong>{stats.modules ?? 0}</strong><small>Modules</small></span><span><strong>{stats.tests ?? 0}</strong><small>Tests</small></span></>
                  : <><span><strong>{stats.modules ?? 0}</strong><small>Modules</small></span><span><strong>{stats.tests ?? 0}</strong><small>Tests</small></span><span><strong>{stats.tasks ?? 0}</strong><small>Tasks</small></span></>}
              </div>
            </div>
            <div className="hackathon-management-meta">
              <span><strong>Course dates</strong>{courseDates(course)}</span>
              <span><strong>Instructor</strong>{course.instructor_detail?.full_name || 'Not assigned'}</span>
              <span><strong>{isLead ? 'Assigned to' : 'Your cohort'}</strong>{isLead ? eligibilityLabel(course) : cohortLabel(access.data?.profile?.branch, access.data?.profile?.year_of_study)}</span>
            </div>
            {isLead && (
              <div className="hackathon-management-actions">
                <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => { setEditing(true); notify.clear() }}>Edit Course</button>
                <button type="button" className="portal-secondary-button" disabled={busy} onClick={togglePublish}>{course.is_published ? 'Unpublish' : 'Publish'}</button>
                <button type="button" className="portal-secondary-button hackathon-delete-action" disabled={busy} onClick={deleteCourse}>Delete Course</button>
              </div>
            )}
          </div>
        </header>
        {editing ? (
          <>
            {alertBox}
            <CourseEditor
              key={`course-edit-${course.id}`}
              item={course}
              user={user}
              onCancel={() => setEditing(false)}
              onSaved={(saved, message) => { setDetail(saved); setEditing(false); notify.success(message); onReload?.() }}
            />
          </>
        ) : (
          <>
            <nav className="hackathon-workspace-tabs course-tabs" aria-label="Course modules">
              {tabs.map(([key, label, Icon]) => (
                <button type="button" key={key} className={tab === key ? 'active' : ''} aria-current={tab === key ? 'page' : undefined} onClick={() => { setTab(key); setModuleFocus(null); notify.clear() }}>
                  <Icon size={15} /><span>{label}</span>
                </button>
              ))}
            </nav>
            {alertBox}
            <div className="course-tab-panel" key={`${course.id}-${tab}`}>
              {tab === 'overview' && isLead && <LeadOverview course={course} onJump={setTab} />}
              {tab === 'details' && <CourseCurriculum {...shared} onOpenModule={openModule} />}
              {tab === 'schedule' && <CourseSchedule {...shared} />}
              {tab === 'chat' && <CourseChat {...shared} />}
              {tab === 'tests' && <CourseTests {...shared} />}
              {tab === 'tasks' && (!isLead && moduleFocus
                ? <ModuleActivities key={moduleFocus} course={course} moduleId={moduleFocus} notify={notify} onSelectModule={openModule} onBack={() => { setModuleFocus(null); setTab('details') }} />
                : <CourseTasks {...shared} onOpenModule={openModule} />)}
              {tab === 'submissions' && isLead && <CourseSubmissions {...shared} />}
              {tab === 'progress' && <CourseProgress {...shared} />}
              {tab === 'feedback' && <CourseFeedback {...shared} />}
              {tab === 'certificate' && <CourseCertificates {...shared} />}
            </div>
          </>
        )}
      </section>
    )
  }

  // ---------------------------------------------------------------- listing
  const filters = isLead ? ['All', 'Published', 'Unpublished'] : ['All', 'Not started', 'In progress', 'Completed']
  const needle = search.trim().toLowerCase()
  const shown = courses.filter((item) => {
    if (needle && ![item.title, item.short_description, item.description, item.instructor_detail?.full_name, ...(item.eligible_branches || [])]
      .some((value) => String(value || '').toLowerCase().includes(needle))) return false
    if (filter === 'All') return true
    if (isLead) return filter === 'Published' ? item.is_published : !item.is_published
    if (filter === 'Not started') return !item.enrollment
    if (filter === 'In progress') return item.enrollment?.status === 'ongoing'
    return item.enrollment?.status === 'completed'
  })
  const profile = access.data?.profile

  return (
    <section className="hackathon-workspace course-workspace">
      {alertBox}
      {!isLead && profile && (
        <div className="course-cohort-banner">
          <GraduationCap size={18} />
          <span>Showing courses assigned to <strong>{cohortLabel(profile.branch, profile.year_of_study)}</strong></span>
          <small>Wrong branch or year? Ask an SLTC Lead to correct it.</small>
        </div>
      )}
      <div className="hackathon-toolbar">
        <label className="portal-search"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search courses, instructors or branches" /></label>
        <select className="hackathon-filter" value={filter} onChange={(event) => setFilter(event.target.value)} aria-label="Filter courses">
          {filters.map((value) => <option key={value}>{value}</option>)}
        </select>
      </div>
      {courses.length === 0 ? (
        <EmptyPanel
          icon={BookOpen}
          title="No courses yet"
          detail={isLead ? 'Create a course, assign it to branches and years, then add its curriculum, timetable, tests and tasks.' : 'Courses assigned to your branch and year will appear here when SLTC publishes them.'}
        />
      ) : shown.length === 0 ? (
        <EmptyPanel title="No courses match" detail="Change the search or filter." />
      ) : (
        <div className="hackathon-listing-grid">
          {shown.map((item) => <CourseCard key={item.id} course={item} isLead={isLead} busy={busy} onOpen={openCourse} />)}
        </div>
      )}
    </section>
  )
}
