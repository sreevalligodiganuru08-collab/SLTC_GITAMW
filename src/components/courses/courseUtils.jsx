import { useCallback, useEffect, useRef, useState } from 'react'
import { portalApi } from '../../lib/portalApi.js'

export const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
export const TEST_TYPES = { topic: 'Topic test', weekly: 'Weekly test', class: 'Class test' }
export const PACE_LABELS = { too_slow: 'Too slow', just_right: 'Just right', too_fast: 'Too fast' }
export const TASK_STATES = {
  open: 'Open',
  submitted: 'Submitted',
  approved: 'Approved',
  needs_changes: 'Needs changes',
  late_allowed: 'Late submission open',
  closed: 'Closed',
  not_submitted: 'Not submitted',
}

// Verified module completion (backend course_completion.py).
export const MODULE_STATUSES = {
  no_activities: 'Not started',
  not_started: 'Not started',
  in_progress: 'In progress',
  submission_pending: 'Submission pending',
  completed: 'Completed',
}
export const ACTIVITY_STATUSES = {
  not_started: 'Not started',
  not_open: 'Not open yet',
  in_progress: 'In progress',
  under_review: 'Submitted · under review',
  approved: 'Approved',
  completed: 'Completed',
  revision_required: 'Revision required',
  missed: 'Missed',
}
export function moduleName(modules, id) {
  const index = (modules || []).findIndex((module) => module.id === id)
  return index >= 0 ? `Module ${index + 1} · ${modules[index].title}` : ''
}

// Tone for the shared StatusBadge: "no activities" reads as not started.
export const moduleBadgeStatus = (status) => (status === 'no_activities' ? 'not_started' : status)

export function yearLabel(year) {
  return { 1: '1st year', 2: '2nd year', 3: '3rd year', 4: '4th year' }[year] || `Year ${year}`
}

export function cohortLabel(branch, year) {
  return [branch, year ? yearLabel(year) : ''].filter(Boolean).join(' · ')
}

export function eligibilityLabel(course) {
  const branches = course?.eligible_branches?.length ? course.eligible_branches.join(', ') : 'All branches'
  const years = course?.eligible_years?.length ? course.eligible_years.map(yearLabel).join(', ') : 'all years'
  return `${branches} · ${years}`
}

export function dateLabel(value) {
  if (!value) return 'Date to be announced'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Date to be announced'
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

// DateFields arrive as YYYY-MM-DD; build a local date so the day never shifts across time zones.
export function parseDay(value) {
  if (!value) return null
  const [year, month, day] = String(value).split('-').map(Number)
  if (!year || !month || !day) return null
  return new Date(year, month - 1, day)
}

export function dayLabel(value) {
  const date = parseDay(value)
  return date ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date) : 'To be announced'
}

export function courseDates(course) {
  if (!course?.starts_on && !course?.ends_on) return 'Dates to be announced'
  if (course.starts_on && course.ends_on) return `${dayLabel(course.starts_on)} — ${dayLabel(course.ends_on)}`
  return course.starts_on ? `Starts ${dayLabel(course.starts_on)}` : `Ends ${dayLabel(course.ends_on)}`
}

export function timeLabel(value) {
  if (!value) return ''
  const [hours, minutes] = String(value).split(':').map(Number)
  const date = new Date()
  date.setHours(hours, minutes || 0, 0, 0)
  return new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' }).format(date)
}

export function fileSize(bytes) {
  if (!bytes) return ''
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function toLocalInput(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset())
  return date.toISOString().slice(0, 16)
}

export function fromLocalInput(value) {
  if (!value) return null
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date.toISOString()
}

export function percentLabel(value) {
  return value === null || value === undefined ? '—' : `${value}%`
}

export function initials(name = '') {
  return name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase() || '').join('') || '?'
}

const URL_PATTERN = /(https?:\/\/[^\s<]+[^\s<.,;:!?)\]'"])/g

// Renders plain text with clickable links; React escapes everything else.
export function Linkified({ text }) {
  const parts = String(text || '').split(URL_PATTERN)
  return parts.map((part, index) => (
    index % 2 === 1
      ? <a key={index} href={part} target="_blank" rel="noreferrer noopener">{part}</a>
      : <span key={index}>{part}</span>
  ))
}

export function ProgressBar({ value, label }) {
  const safe = Math.max(0, Math.min(100, Number(value) || 0))
  return (
    <span className="course-progress-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={safe} aria-label={label}>
      <i style={{ width: `${safe}%` }} />
    </span>
  )
}

export function EmptyPanel({ title, detail, icon: Icon }) {
  return (
    <div className="portal-empty">
      {Icon && <span className="portal-empty-icon"><Icon size={20} /></span>}
      <strong>{title}</strong>
      {detail && <p>{detail}</p>}
    </div>
  )
}

/** Loads a course API resource and exposes reload/setData. Ignores stale responses. */
export function useCourseData(path) {
  const [state, setState] = useState({ data: null, loading: Boolean(path), error: '' })
  const requestId = useRef(0)
  const reload = useCallback(async ({ quiet = false } = {}) => {
    if (!path) return null
    const id = ++requestId.current
    if (!quiet) setState((current) => ({ ...current, loading: true, error: '' }))
    try {
      const data = await portalApi(path)
      if (id === requestId.current) setState({ data, loading: false, error: '' })
      return data
    } catch (loadError) {
      if (id === requestId.current) {
        setState((current) => ({ ...current, loading: false, error: loadError.message || 'This section could not be loaded.' }))
      }
      return null
    }
  }, [path])
  useEffect(() => { reload() }, [reload])
  const setData = useCallback((data) => setState((current) => ({ ...current, data })), [])
  return { ...state, reload, setData }
}

/** Runs an API action with a busy flag and reports success or failure to the workspace alert. */
export function useCourseAction(notify) {
  const [busy, setBusy] = useState(false)
  const run = useCallback(async (action, successMessage) => {
    setBusy(true)
    notify.clear()
    try {
      const result = await action()
      if (successMessage) notify.success(successMessage)
      return { ok: true, result }
    } catch (actionError) {
      notify.error(actionError.message || 'The request could not be completed.')
      return { ok: false, error: actionError }
    } finally {
      setBusy(false)
    }
  }, [notify])
  return [busy, run]
}

/** Calls ``refresh`` when the student returns to the tab or window, so Lead reviews show up without a reload. */
export function useRefreshOnReturn(refresh, enabled = true) {
  useEffect(() => {
    if (!enabled) return undefined
    const onReturn = () => { if (document.visibilityState === 'visible') refresh() }
    window.addEventListener('focus', onReturn)
    document.addEventListener('visibilitychange', onReturn)
    return () => {
      window.removeEventListener('focus', onReturn)
      document.removeEventListener('visibilitychange', onReturn)
    }
  }, [refresh, enabled])
}

export function jsonBody(value) {
  return { body: JSON.stringify(value) }
}
