import { useEffect, useMemo, useState } from 'react'
import {
  Award,
  CalendarDays,
  Check,
  ChevronRight,
  Download,
  MapPin,
  QrCode,
  Search,
  Star,
  UsersRound,
  X,
} from 'lucide-react'
import { portalApi } from '../lib/portalApi.js'
import CertificateWorkspace from './CertificateWorkspace.jsx'
import BootcampAttendance from './attendance/BootcampAttendance.jsx'
import BootcampQrPass from './attendance/BootcampQrPass.jsx'

function formatDate(value) {
  if (!value) return 'To be announced'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'To be announced' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

function toLocal(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset())
  return date.toISOString().slice(0, 16)
}

function ratingControl(value, onChange, label) {
  return (
    <label className="bootcamp-feedback-rating">
      <span>{label}</span>
      <div>
        {[1, 2, 3, 4, 5].map((rating) => (
          <button type="button" key={rating} className={rating <= value ? 'active' : ''} onClick={() => onChange(rating)} aria-label={`${rating} star${rating > 1 ? 's' : ''}`}>
            <Star size={17} fill={rating <= value ? 'currentColor' : 'none'} />
          </button>
        ))}
      </div>
    </label>
  )
}

const REGISTRATION_REFRESH_MS = 15000

export default function BootcampWorkspace({ bootcamps, registrations, activity, certificates, feedback, students, isLead, user, onReload, onRefreshRegistrations }) {
  const [tab, setTab] = useState(isLead ? 'manage' : 'explore')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [categoryFilter, setCategoryFilter] = useState('all')
  const [selected, setSelected] = useState(null)
  const [registerFor, setRegisterFor] = useState(null)
  const [form, setForm] = useState({
    title: '', short_description: '', description: '', starts_at: '', ends_at: '',
    registration_opens_at: '', registration_deadline: '', venue_or_mode: '',
    instructor: '', eligibility: '', topics: '', agenda: '', eligible_departments: '',
    eligible_years: '', max_participants: '', certificate_available: true, is_published: true, banner: null,
  })
  const [registrationForm, setRegistrationForm] = useState({
    student_name: user?.full_name || '', email: user?.email || '', college_id: '',
    department: '', year_of_study: '', phone_number: '',
  })
  const [feedbackForm, setFeedbackForm] = useState({
    bootcamp: '', overall_rating: 0, content_rating: 0, instructor_rating: 0,
    organization_rating: 0, comments: '', suggestions: '',
  })
  const [busy, setBusy] = useState(false)
  const [passFor, setPassFor] = useState(null)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const myRegistrations = activity?.bootcamps || []
  const certificatesForUser = certificates || []
  const approved = (row) => row.status === 'approved'

  const visibleBootcamps = useMemo(() => bootcamps.filter((item) => {
    const now = new Date()
    const query = search.trim().toLowerCase()
    const matchesQuery = !query || [item.title, item.description, item.instructor, item.venue_or_mode]
      .some((value) => value?.toLowerCase().includes(query))
    const matchesCategory = categoryFilter === 'all' || item.topics?.some((topic) => topic.toLowerCase().includes(categoryFilter.toLowerCase()))
    const state = item.ends_at && new Date(item.ends_at) < now ? 'completed' : item.starts_at && new Date(item.starts_at) <= now ? 'ongoing' : 'upcoming'
    return matchesQuery && matchesCategory && (statusFilter === 'all' || state === statusFilter)
  }), [bootcamps, search, categoryFilter, statusFilter])

  const categories = useMemo(() => [...new Set(bootcamps.flatMap((item) => item.topics || []).filter(Boolean))], [bootcamps])

  // While a lead is looking at the dashboard or the registrations list, pick up new
  // registrations without a page reload. Polling pauses while the browser tab is hidden.
  useEffect(() => {
    if (!isLead || !onRefreshRegistrations || !['manage', 'registrations'].includes(tab)) return undefined
    let inFlight = false
    const refresh = () => {
      if (document.hidden || inFlight) return
      inFlight = true
      Promise.resolve(onRefreshRegistrations())
        .catch(() => {}) // A missed background refresh is retried on the next tick.
        .finally(() => { inFlight = false })
    }
    refresh()
    const timer = setInterval(refresh, REGISTRATION_REFRESH_MS)
    const handleVisibility = () => { if (!document.hidden) refresh() }
    document.addEventListener('visibilitychange', handleVisibility)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [isLead, tab, onRefreshRegistrations])

  async function reload(message) {
    if (message) setNotice(message)
    setError('')
    await onReload?.()
  }

  async function submitBootcamp(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setNotice('')
    try {
      // The banner is only sent as a file upload; a JSON `banner: null` is rejected.
      const { banner: _banner, ...fields } = form
      const payload = {
        ...fields,
        topics: form.topics.split(',').map((item) => item.trim()).filter(Boolean),
        agenda: form.agenda.split('\n').map((item) => item.trim()).filter(Boolean),
        eligible_departments: form.eligible_departments.split(',').map((item) => item.trim()).filter(Boolean),
        eligible_years: form.eligible_years.split(',').map((item) => item.trim()).filter(Boolean),
        max_participants: form.max_participants ? Number(form.max_participants) : null,
        starts_at: new Date(form.starts_at).toISOString(),
        ends_at: new Date(form.ends_at).toISOString(),
        registration_opens_at: form.registration_opens_at ? new Date(form.registration_opens_at).toISOString() : null,
        registration_deadline: form.registration_deadline ? new Date(form.registration_deadline).toISOString() : null,
      }
      let requestBody = JSON.stringify(payload)
      if (form.banner) {
        const formData = new FormData()
        Object.entries(payload).forEach(([key, value]) => {
          if (key === 'banner') return
          if (Array.isArray(value)) value.forEach((item) => formData.append(key, item))
          else if (value !== null && value !== undefined) formData.append(key, String(value))
        })
        formData.append('banner', form.banner)
        requestBody = formData
      }
      await portalApi('/api/bootcamps/', { method: 'POST', body: requestBody })
      setForm((current) => ({ ...current, title: '', short_description: '', description: '', starts_at: '', ends_at: '', banner: null }))
      await reload('Bootcamp saved successfully.')
      setTab('manage')
    } catch (actionError) {
      setError(actionError.message || 'The bootcamp could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  async function register() {
    setBusy(true)
    setError('')
    try {
      await portalApi(`/api/bootcamps/${registerFor.id}/register/`, {
        method: 'POST',
        body: JSON.stringify(registrationForm),
      })
      setRegisterFor(null)
      await reload('Registration submitted successfully.')
    } catch (actionError) {
      setError(actionError.message || 'Registration could not be completed.')
    } finally {
      setBusy(false)
    }
  }

  async function updateRegistration(row, payload) {
    setBusy(true)
    setError('')
    try {
      await portalApi(`/api/bootcamp-registrations/${row.id}/`, { method: 'PATCH', body: JSON.stringify(payload) })
      await reload('Registration updated.')
    } catch (actionError) {
      setError(actionError.message || 'The registration could not be updated.')
    } finally {
      setBusy(false)
    }
  }

  async function submitFeedback(event) {
    event.preventDefault()
    if (!feedbackForm.bootcamp) return setError('Select a bootcamp.')
    if (![feedbackForm.overall_rating, feedbackForm.content_rating, feedbackForm.instructor_rating, feedbackForm.organization_rating].every((value) => value >= 1)) {
      return setError('Please complete all rating categories.')
    }
    setBusy(true)
    setError('')
    try {
      await portalApi('/api/bootcamp-feedback/', { method: 'POST', body: JSON.stringify(feedbackForm) })
      await reload('Feedback submitted successfully.')
      setTab('registrations')
    } catch (actionError) {
      setError(actionError.message || 'Feedback could not be submitted.')
    } finally {
      setBusy(false)
    }
  }

  const studentTabs = [
    ['explore', 'Explore'],
    ['registrations', 'My Registrations'],
    ['feedback', 'Feedback'],
    ['certificates', 'Certificates'],
  ]
  const leadTabs = [
    ['manage', 'Bootcamp Dashboard'],
    ['create', 'Create Bootcamp'],
    ['registrations', 'Registrations'],
    ['attendance', 'Attendance'],
    ['feedback', 'Feedback'],
    ['certificates', 'Certificates'],
  ]

  return (
    <div className="bootcamp-module">
      <div className="bootcamp-subnav">
        {(isLead ? leadTabs : studentTabs).map(([id, label]) => (
          <button key={id} className={tab === id ? 'active' : ''} onClick={() => { setTab(id); setSelected(null); setError(''); setNotice('') }}>{label}</button>
        ))}
      </div>

      {(notice || error) && <div className={`bootcamp-alert ${error ? 'error' : 'success'}`} role="status"><span>{error || notice}</span><button onClick={() => { setError(''); setNotice('') }}><X size={14} /></button></div>}

      {(tab === 'explore' || (isLead && tab === 'manage')) && (
        <>
          {isLead && (
            <div className="bootcamp-metrics">
              <article><strong>{bootcamps.length}</strong><span>Total bootcamps</span></article>
              <article><strong>{bootcamps.filter((item) => item.starts_at && new Date(item.starts_at) > new Date()).length}</strong><span>Upcoming</span></article>
              <article><strong>{registrations.length}</strong><span>Total registrations</span></article>
              <article><strong>{bootcamps.filter((item) => item.ends_at && new Date(item.ends_at) < new Date()).length}</strong><span>Completed</span></article>
            </div>
          )}
          <div className="bootcamp-toolbar">
            <label className="bootcamp-search"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search bootcamps" /></label>
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
              <option value="all">All statuses</option><option value="upcoming">Upcoming</option><option value="ongoing">Ongoing</option><option value="completed">Completed</option>
            </select>
            <select value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)}>
              <option value="all">All topics</option>{categories.map((category) => <option key={category}>{category}</option>)}
            </select>
          </div>
          {selected ? (
            <BootcampDetails bootcamp={selected} isLead={isLead} onClose={() => setSelected(null)} onRegister={() => setRegisterFor(selected)} />
          ) : (
            <div className="bootcamp-card-grid">
              {visibleBootcamps.map((item) => {
                const count = registrations.filter((row) => row.bootcamp.id === item.id).length
                const registered = myRegistrations.some((row) => row.bootcamp.id === item.id)
                const closed = item.registration_deadline && new Date(item.registration_deadline) < new Date()
                return (
                  <article className="bootcamp-card" key={item.id}>
                    <div className="bootcamp-card-banner">{item.banner ? <img src={item.banner_download || item.banner} alt="" /> : <div><Award size={28} /><span>SLTC BOOTCAMP</span></div>}</div>
                    <div className="bootcamp-card-body">
                      <span className="bootcamp-eyebrow">{item.topics?.[0] || 'HANDS-ON LEARNING'}</span>
                      <h3>{item.title}</h3>
                      <p>{item.short_description || item.description}</p>
                      <div className="bootcamp-meta"><span><CalendarDays size={14} /> {formatDate(item.starts_at)}</span><span><MapPin size={14} /> {item.venue_or_mode || 'Venue to be announced'}</span></div>
                      {isLead ? <span className="bootcamp-seats"><UsersRound size={14} /> {count} registered</span> : <span className="bootcamp-seats"><UsersRound size={14} /> {item.max_participants ? `${Math.max(0, item.max_participants - count)} seats available` : 'Open capacity'}</span>}
                      <div className="bootcamp-card-actions"><button className="bootcamp-secondary" onClick={() => setSelected(item)}>View details</button>{!isLead && <button className="bootcamp-primary" disabled={registered || closed} onClick={() => { setRegistrationForm((current) => ({ ...current, department: current.department, year_of_study: current.year_of_study })); setRegisterFor(item) }}>{registered ? <><Check size={14} /> Registered</> : closed ? 'Closed' : 'Register'}</button>}</div>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </>
      )}

      {tab === 'create' && isLead && (
        <form className="bootcamp-form" onSubmit={submitBootcamp}>
          <div className="bootcamp-form-grid">
            {[
              ['title', 'Bootcamp title', 'text', true],
              ['short_description', 'Short description', 'text', false],
              ['instructor', 'Instructor', 'text', false],
              ['venue_or_mode', 'Venue or meeting link', 'text', true],
              ['starts_at', 'Start date and time', 'datetime-local', true],
              ['ends_at', 'End date and time', 'datetime-local', true],
              ['registration_opens_at', 'Registration opens', 'datetime-local', false],
              ['registration_deadline', 'Registration deadline', 'datetime-local', false],
              ['max_participants', 'Maximum participants', 'number', false],
            ].map(([key, label, type, required]) => <label key={key}><span>{label}</span><input type={type} required={required} min={type === 'number' ? 1 : undefined} value={form[key]} onChange={(event) => setForm((current) => ({ ...current, [key]: event.target.value }))} /></label>)}
            <label className="bootcamp-wide"><span>Full description</span><textarea rows={4} required value={form.description} onChange={(event) => setForm((current) => ({ ...current, description: event.target.value }))} /></label>
            <label className="bootcamp-wide"><span>Topics (comma separated)</span><input value={form.topics} onChange={(event) => setForm((current) => ({ ...current, topics: event.target.value }))} /></label>
            <label className="bootcamp-wide"><span>Agenda (one item per line)</span><textarea rows={4} value={form.agenda} onChange={(event) => setForm((current) => ({ ...current, agenda: event.target.value }))} /></label>
            <label className="bootcamp-wide"><span>Eligibility criteria</span><textarea rows={3} value={form.eligibility} onChange={(event) => setForm((current) => ({ ...current, eligibility: event.target.value }))} /></label>
            <label><span>Eligible departments (comma separated)</span><input value={form.eligible_departments} onChange={(event) => setForm((current) => ({ ...current, eligible_departments: event.target.value }))} /></label>
            <label><span>Eligible study years (comma separated)</span><input value={form.eligible_years} onChange={(event) => setForm((current) => ({ ...current, eligible_years: event.target.value }))} /></label>
            <label className="bootcamp-wide"><span>Bootcamp banner</span><input type="file" accept="image/*" onChange={(event) => setForm((current) => ({ ...current, banner: event.target.files?.[0] || null }))} /></label>
          </div>
          <label className="bootcamp-check"><input type="checkbox" checked={form.certificate_available} onChange={(event) => setForm((current) => ({ ...current, certificate_available: event.target.checked }))} /> Certificate available</label>
          <div className="bootcamp-form-actions"><button type="button" className="bootcamp-secondary" onClick={() => setTab('manage')}>Cancel</button><button type="submit" className="bootcamp-primary" disabled={busy}>{busy ? 'Saving…' : 'Publish bootcamp'}</button></div>
        </form>
      )}

      {tab === 'registrations' && (
        <div className="bootcamp-table-wrap">
          {isLead ? (
            <table className="bootcamp-table"><thead><tr><th>Student</th><th>Department</th><th>Year</th><th>Email</th><th>Status</th><th>Actions</th></tr></thead><tbody>
              {registrations.map((row) => <tr key={row.id}><td><strong>{row.user.full_name}</strong><small>{row.college_id || row.user.username}</small></td><td>{row.department || '—'}</td><td>{row.year_of_study || '—'}</td><td>{row.user.email}</td><td><span className={`bootcamp-status ${row.status}`}>{row.status}</span></td><td><div className="bootcamp-row-actions"><button onClick={() => updateRegistration(row, { status: 'approved' })} disabled={busy}>Approve</button><button onClick={() => updateRegistration(row, { status: 'rejected' })} disabled={busy}>Reject</button></div></td></tr>)}
            </tbody></table>
          ) : (
            <div className="bootcamp-registration-list">{myRegistrations.map((row) => <article key={row.id}><div><span className="bootcamp-eyebrow">REGISTRATION</span><h3>{row.bootcamp.title}</h3><p>Registered {formatDate(row.created_at)}</p></div><div className="bootcamp-registration-status"><span className={`bootcamp-status ${row.status}`}>{row.status}</span><span>{row.attendance_status?.replace('_', ' ') || 'Not marked'} attendance</span>{row.certificate_eligible && <span className="bootcamp-eligible"><Award size={14} /> Certificate eligible</span>}{row.status === 'approved' ? <button type="button" className="bootcamp-primary qr-pass-open" onClick={() => setPassFor(row.id)}><QrCode size={14} /> My QR Pass</button> : row.status === 'pending' && <span>QR pass available after approval</span>}</div></article>)}</div>
          )}
        </div>
      )}

      {tab === 'attendance' && isLead && <BootcampAttendance onAttendanceChange={onReload} />}

      {tab === 'attendance' && isLead && (
        <div className="bootcamp-table-wrap"><h3 className="attendance-overall-heading">Overall attendance &amp; certificate eligibility</h3><table className="bootcamp-table"><thead><tr><th>Student</th><th>Bootcamp</th><th>Attendance</th><th>Participation</th><th>Remarks</th><th>Eligible</th></tr></thead><tbody>
          {registrations.map((row) => <tr key={row.id}><td><strong>{row.user.full_name}</strong></td><td>{row.bootcamp.title}</td><td><select value={row.attendance_status} onChange={(event) => updateRegistration(row, { attendance_status: event.target.value })}><option value="not_marked">Not marked</option><option value="present">Present</option><option value="absent">Absent</option></select></td><td><input defaultValue={row.participation_status} onBlur={(event) => { if (event.target.value !== row.participation_status) updateRegistration(row, { participation_status: event.target.value }) }} /></td><td><input defaultValue={row.remarks} onBlur={(event) => { if (event.target.value !== row.remarks) updateRegistration(row, { remarks: event.target.value }) }} /></td><td><span className={row.certificate_eligible ? 'bootcamp-eligible' : ''}>{row.certificate_eligible ? 'Eligible' : 'Not eligible'}</span></td></tr>)}
        </tbody></table></div>
      )}

      {tab === 'feedback' && (
        isLead ? (
          <div className="bootcamp-feedback-list">{(feedback || []).map((row) => <article key={row.id}><div><strong>{row.user.full_name}</strong><span>{row.bootcamp.title}</span></div><div className="bootcamp-feedback-score"><Star size={15} fill="currentColor" /> {row.overall_rating}/5</div><p>{row.comments || 'No written feedback.'}</p><small>{formatDate(row.created_at)}</small></article>)}</div>
        ) : (
          <form className="bootcamp-feedback-form" onSubmit={submitFeedback}>
            <label><span>Bootcamp</span><select required value={feedbackForm.bootcamp} onChange={(event) => setFeedbackForm((current) => ({ ...current, bootcamp: event.target.value }))}><option value="">Select completed bootcamp</option>{myRegistrations.filter((row) => row.status === 'approved' && row.bootcamp.ends_at && new Date(row.bootcamp.ends_at) < new Date()).map((row) => <option key={row.bootcamp.id} value={row.bootcamp.id}>{row.bootcamp.title}</option>)}</select></label>
            {ratingControl(feedbackForm.overall_rating, (value) => setFeedbackForm((current) => ({ ...current, overall_rating: value })), 'Overall rating')}
            {ratingControl(feedbackForm.content_rating, (value) => setFeedbackForm((current) => ({ ...current, content_rating: value })), 'Content quality')}
            {ratingControl(feedbackForm.instructor_rating, (value) => setFeedbackForm((current) => ({ ...current, instructor_rating: value })), 'Instructor rating')}
            {ratingControl(feedbackForm.organization_rating, (value) => setFeedbackForm((current) => ({ ...current, organization_rating: value })), 'Organization')}
            <label><span>Written feedback</span><textarea rows={4} value={feedbackForm.comments} onChange={(event) => setFeedbackForm((current) => ({ ...current, comments: event.target.value }))} /></label>
            <label><span>Suggestions</span><textarea rows={3} value={feedbackForm.suggestions} onChange={(event) => setFeedbackForm((current) => ({ ...current, suggestions: event.target.value }))} /></label>
            <button className="bootcamp-primary" type="submit" disabled={busy}>Submit feedback</button>
          </form>
        )
      )}

      {tab === 'certificates' && !isLead && (
        <div className="bootcamp-certificate-grid">{certificatesForUser.map((certificate) => <article key={certificate.id}><span className="bootcamp-eyebrow">PARTICIPATION CERTIFICATE</span><h3>{certificate.event_name}</h3><p>{certificate.recipient_name}</p><strong>{certificate.certificate_id}</strong><a href={`/api/general-certificates/${certificate.id}/download/`} target="_blank" rel="noreferrer"><Download size={15} /> Download</a></article>)}</div>
      )}

      {tab === 'certificates' && isLead && (
        <CertificateWorkspace
          isLead
          students={students}
          initialCertificates={certificatesForUser}
          onReload={onReload}
        />
      )}

      {passFor && <BootcampQrPass registrationId={passFor} onClose={() => setPassFor(null)} />}

      {registerFor && (
        <div className="bootcamp-modal-backdrop" role="presentation" onMouseDown={() => setRegisterFor(null)}>
          <form className="bootcamp-modal" onMouseDown={(event) => event.stopPropagation()} onSubmit={(event) => { event.preventDefault(); register() }}>
            <div className="bootcamp-modal-heading"><div><span className="bootcamp-eyebrow">REGISTRATION</span><h2>{registerFor.title}</h2></div><button type="button" onClick={() => setRegisterFor(null)}><X size={18} /></button></div>
            {['student_name', 'email', 'college_id', 'department', 'year_of_study', 'phone_number'].map((key) => <label key={key}><span>{key === 'college_id' ? 'College ID / Roll Number' : key === 'year_of_study' ? 'Year of Study' : key === 'phone_number' ? 'Phone Number' : key[0].toUpperCase() + key.slice(1).replace('_', ' ')}</span><input required type={key === 'email' ? 'email' : key === 'phone_number' ? 'tel' : 'text'} value={registrationForm[key]} onChange={(event) => setRegistrationForm((current) => ({ ...current, [key]: event.target.value }))} /></label>)}
            <button className="bootcamp-primary" type="submit" disabled={busy}>Submit registration</button>
          </form>
        </div>
      )}
    </div>
  )
}

function BootcampDetails({ bootcamp, isLead, onClose, onRegister }) {
  return (
    <article className="bootcamp-details">
      <button className="bootcamp-back" type="button" onClick={onClose}>← Back to bootcamps</button>
      <div className="bootcamp-details-banner">{bootcamp.banner ? <img src={bootcamp.banner_download || bootcamp.banner} alt="" /> : <div><Award size={40} /><strong>{bootcamp.title}</strong></div>}</div>
      <div className="bootcamp-details-heading"><div><span className="bootcamp-eyebrow">BOOTCAMP DETAILS</span><h2>{bootcamp.title}</h2></div>{!isLead && <button className="bootcamp-primary" onClick={onRegister}>Register now <ChevronRight size={16} /></button>}</div>
      <p className="bootcamp-details-description">{bootcamp.description}</p>
      <div className="bootcamp-details-grid">
        <section><h3>Learning topics</h3><div className="bootcamp-topic-list">{bootcamp.topics?.map((topic) => <span key={topic}>{topic}</span>)}</div></section>
        <section><h3>Agenda</h3>{bootcamp.agenda?.length ? <ul>{bootcamp.agenda.map((item) => <li key={item}>{item}</li>)}</ul> : <p>Agenda to be announced.</p>}</section>
        <section><h3>Schedule</h3><p>{formatDate(bootcamp.starts_at)} — {formatDate(bootcamp.ends_at)}</p><p>Registration closes {formatDate(bootcamp.registration_deadline)}</p></section>
        <section><h3>Venue & instructor</h3><p>{bootcamp.venue_or_mode || 'Venue to be announced'}</p><p>{bootcamp.instructor || 'Instructor to be announced'}</p></section>
        <section><h3>Eligibility</h3><p>{bootcamp.eligibility || 'Open to eligible SLTC students.'}</p></section>
      </div>
    </article>
  )
}
