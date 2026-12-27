import { useMemo, useState } from 'react'
import { CalendarDays, Clock, MapPin, MonitorPlay, Pencil, Plus, Trash2 } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { DAYS, EmptyPanel, courseDates, jsonBody, parseDay, timeLabel, useCourseAction, useCourseData } from './courseUtils.jsx'
import StatusBadge from '../StatusBadge.jsx'

const emptySlot = { day_of_week: 0, starts_at: '', ends_at: '', title: '', mode: 'offline', location: '' }

function atTime(day, value) {
  const [hours, minutes] = String(value).split(':').map(Number)
  const date = new Date(day)
  date.setHours(hours, minutes || 0, 0, 0)
  return date
}

/** The next upcoming (or currently running) class within the course dates. */
export function findNextClass(slots, course, now = new Date()) {
  if (!slots?.length) return null
  const first = parseDay(course.starts_on)
  const last = parseDay(course.ends_on)
  if (last) last.setHours(23, 59, 59, 999)
  const base = first && first > now ? first : now
  const sorted = [...slots].sort((a, b) => a.starts_at.localeCompare(b.starts_at))
  for (let offset = 0; offset < 14; offset += 1) {
    const day = new Date(base)
    day.setDate(base.getDate() + offset)
    const weekday = (day.getDay() + 6) % 7
    for (const slot of sorted) {
      if (slot.day_of_week !== weekday) continue
      const startAt = atTime(day, slot.starts_at)
      const endAt = atTime(day, slot.ends_at)
      if (endAt <= now || (first && startAt < first) || (last && startAt > last)) continue
      return { slot, startAt, endAt, live: startAt <= now }
    }
  }
  return null
}

function SlotLocation({ slot }) {
  if (!slot.location) return <span className="course-muted">{slot.mode === 'online' ? 'Online · link to be shared' : 'Venue to be announced'}</span>
  if (/^https?:\/\//i.test(slot.location)) {
    return <a href={slot.location} target="_blank" rel="noreferrer noopener"><MonitorPlay size={14} /> Join online class</a>
  }
  return <span><MapPin size={14} /> {slot.location}</span>
}

function SlotForm({ initial, busy, onSubmit, onCancel }) {
  const [values, setValues] = useState(() => ({ ...emptySlot, ...initial, starts_at: initial?.starts_at?.slice(0, 5) || '', ends_at: initial?.ends_at?.slice(0, 5) || '' }))
  const [error, setError] = useState('')
  const update = (key, value) => setValues((current) => ({ ...current, [key]: value }))
  return (
    <form className="course-inline-form" onSubmit={(event) => {
      event.preventDefault()
      if (!values.starts_at || !values.ends_at) { setError('Choose the class start and end time.'); return }
      if (values.ends_at <= values.starts_at) { setError('The class must end after it starts.'); return }
      setError('')
      onSubmit({ ...values, day_of_week: Number(values.day_of_week), title: values.title.trim(), location: values.location.trim() })
    }}>
      <div className="course-form-grid course-form-grid-3">
        <label>Day<select value={values.day_of_week} onChange={(event) => update('day_of_week', event.target.value)}>{DAYS.map((day, index) => <option key={day} value={index}>{day}</option>)}</select></label>
        <label>Starts at<input type="time" required value={values.starts_at} onChange={(event) => update('starts_at', event.target.value)} /></label>
        <label>Ends at<input type="time" required value={values.ends_at} onChange={(event) => update('ends_at', event.target.value)} /></label>
        <label>Class or topic<input maxLength={180} value={values.title} onChange={(event) => update('title', event.target.value)} placeholder="e.g. Theory · Lab session" /></label>
        <label>Mode<select value={values.mode} onChange={(event) => update('mode', event.target.value)}><option value="offline">Offline</option><option value="online">Online</option></select></label>
        <label>{values.mode === 'online' ? 'Meeting link' : 'Room / venue'}<input maxLength={300} value={values.location} onChange={(event) => update('location', event.target.value)} placeholder={values.mode === 'online' ? 'https://meet…' : 'e.g. AI Lab 2'} /></label>
      </div>
      {error && <p className="portal-error" role="alert">{error}</p>}
      <div className="course-inline-actions">
        {onCancel && <button type="button" className="portal-secondary-button" onClick={onCancel}>Cancel</button>}
        <button type="submit" className="portal-primary-button" disabled={busy}>{initial?.id ? 'Save class' : 'Add class'}</button>
      </div>
    </form>
  )
}

export default function CourseSchedule({ course, isLead, notify, onCourseChanged }) {
  const timetable = useCourseData(`/api/courses/${course.id}/timetable/`)
  const [busy, run] = useCourseAction(notify)
  const [adding, setAdding] = useState(false)
  const [editingId, setEditingId] = useState(null)
  const slots = timetable.data?.slots || []
  const next = useMemo(() => findNextClass(slots, course), [slots, course])
  const days = DAYS.map((label, index) => ({ label, index, slots: slots.filter((slot) => slot.day_of_week === index) })).filter((day) => day.slots.length || isLead)

  if (timetable.loading) return <div className="portal-loading-inline">Loading timetable…</div>
  if (timetable.error) return <EmptyPanel title="Timetable unavailable" detail={timetable.error} />

  const togglePublish = async () => {
    const publish = !course.timetable_published
    if (publish && !slots.length) { notify.error('Add at least one class before publishing the timetable.'); return }
    const result = await run(() => portalApi(`/api/courses/${course.id}/`, { method: 'PATCH', ...jsonBody({ timetable_published: publish }) }), publish ? 'Timetable published to students.' : 'Timetable hidden from students.')
    if (result.ok) { onCourseChanged?.(result.result); timetable.reload({ quiet: true }) }
  }

  const removeSlot = async (slot) => {
    if (!window.confirm(`Remove the ${DAYS[slot.day_of_week]} ${timeLabel(slot.starts_at)} class?`)) return
    const result = await run(() => portalApi(`/api/course-timetable/${slot.id}/`, { method: 'DELETE' }), 'Class removed from the timetable.')
    if (result.ok) timetable.reload({ quiet: true })
  }

  return (
    <div className="course-panel-stack">
      {isLead ? (
        <section className={`course-publish-banner${course.timetable_published ? ' is-live' : ''}`}>
          <div>
            <span className="portal-kicker">PUBLISH TIMETABLE</span>
            <strong>{course.timetable_published ? 'Published — students can see this timetable' : 'Draft — students cannot see the timetable yet'}</strong>
            <small>{courseDates(course)} · {slots.length} weekly class{slots.length === 1 ? '' : 'es'}</small>
          </div>
          <button type="button" className={course.timetable_published ? 'portal-secondary-button' : 'portal-primary-button'} disabled={busy} onClick={togglePublish}>
            {course.timetable_published ? 'Unpublish timetable' : 'Publish timetable'}
          </button>
        </section>
      ) : (
        next ? (
          <section className={`course-next-class${next.live ? ' is-live' : ''}`}>
            <span className="course-next-icon"><Clock size={20} /></span>
            <div>
              <span className="portal-kicker">{next.live ? 'HAPPENING NOW' : 'NEXT CLASS'}</span>
              <strong>{new Intl.DateTimeFormat(undefined, { weekday: 'long', day: 'numeric', month: 'short' }).format(next.startAt)} · {timeLabel(next.slot.starts_at)} – {timeLabel(next.slot.ends_at)}</strong>
              <small>{next.slot.title || 'Class'} · <SlotLocation slot={next.slot} /></small>
            </div>
            {next.live && <StatusBadge status="live" />}
          </section>
        ) : null
      )}

      <section className="course-section">
        <div className="course-section-heading">
          <div><span className="portal-kicker">CLASS TIMETABLE</span><h3>Weekly schedule</h3><p>{courseDates(course)} · times are college local time.</p></div>
          {isLead && !adding && <button type="button" className="portal-primary-button" onClick={() => setAdding(true)}><Plus size={16} /> Add class</button>}
        </div>
        {isLead && adding && <SlotForm busy={busy} onCancel={() => setAdding(false)} onSubmit={async (payload) => {
          const result = await run(() => portalApi(`/api/courses/${course.id}/timetable/`, { method: 'POST', ...jsonBody(payload) }), 'Class added to the timetable.')
          if (result.ok) { setAdding(false); timetable.reload({ quiet: true }); onCourseChanged?.() }
        }} />}
        {!isLead && !timetable.data?.published ? (
          <EmptyPanel icon={CalendarDays} title="Timetable not published yet" detail="Your instructor will publish class days and timings here." />
        ) : slots.length === 0 && !isLead ? (
          <EmptyPanel icon={CalendarDays} title="No classes scheduled" detail="Class timings will appear here." />
        ) : (
          <div className="course-week-grid">
            {days.map((day) => (
              <div className="course-week-day" key={day.label}>
                <h4>{day.label}</h4>
                {day.slots.length === 0 ? <span className="course-muted">No class</span> : day.slots.map((slot) => (
                  editingId === slot.id ? (
                    <SlotForm key={slot.id} initial={slot} busy={busy} onCancel={() => setEditingId(null)} onSubmit={async (payload) => {
                      const result = await run(() => portalApi(`/api/course-timetable/${slot.id}/`, { method: 'PATCH', ...jsonBody(payload) }), 'Class updated.')
                      if (result.ok) { setEditingId(null); timetable.reload({ quiet: true }) }
                    }} />
                  ) : (
                    <article className="course-slot-card" key={slot.id}>
                      <strong>{timeLabel(slot.starts_at)} – {timeLabel(slot.ends_at)}</strong>
                      <span>{slot.title || 'Class'}</span>
                      <span className={`course-mode-tag mode-${slot.mode}`}>{slot.mode === 'online' ? 'Online' : 'Offline'}</span>
                      <small><SlotLocation slot={slot} /></small>
                      {isLead && <div className="course-row-actions">
                        <button type="button" className="portal-small-button" onClick={() => setEditingId(slot.id)} aria-label="Edit class"><Pencil size={14} /></button>
                        <button type="button" className="portal-small-button portal-danger-button" disabled={busy} onClick={() => removeSlot(slot)} aria-label="Remove class"><Trash2 size={14} /></button>
                      </div>}
                    </article>
                  )
                ))}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
