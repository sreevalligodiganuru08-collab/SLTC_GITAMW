import { useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft, Award, BarChart3, CalendarDays, Check, ClipboardList, Download, FileText, ListChecks,
  MapPin, MessageSquareQuote, QrCode, Search, Star, UsersRound, X,
} from 'lucide-react'
import { portalApi } from '../lib/portalApi.js'
import FeedbackFormCard from './feedback/FeedbackFormCard.jsx'
import FeedbackManager from './feedback/FeedbackManager.jsx'
import AttendanceOverview from './attendance/AttendanceOverview.jsx'
import BootcampCertificates from './attendance/BootcampCertificates.jsx'
import SessionManager from './attendance/SessionManager.jsx'
import StudentAttendance from './attendance/StudentAttendance.jsx'
import { toLocalInput } from './attendance/format.js'
import '../eventPortal.css'
import StatusBadge from './StatusBadge.jsx'
import CertificateIdLink from './certificates/CertificateIdLink.jsx'

function formatDate(value) {
  if (!value) return 'To be announced'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'To be announced' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

function bootcampState(item) {
  const now = new Date()
  if (item.ends_at && new Date(item.ends_at) < now) return 'completed'
  if (item.starts_at && new Date(item.starts_at) <= now) return 'ongoing'
  return 'upcoming'
}

const STATE_BADGE = { upcoming: ['Upcoming'], ongoing: ['Ongoing'], completed: ['Completed'] }
const REGISTRATION_REFRESH_MS = 15000
const EMPTY_FORM = {
  title: '', short_description: '', description: '', starts_at: '', ends_at: '',
  registration_opens_at: '', registration_deadline: '', venue_or_mode: '',
  instructor: '', eligibility: '', topics: '', agenda: '', eligible_departments: '',
  eligible_years: '', max_participants: '', certificate_available: true, is_published: true,
}

function formFromBootcamp(item) {
  return {
    ...EMPTY_FORM,
    ...Object.fromEntries(['title', 'short_description', 'description', 'venue_or_mode', 'instructor', 'eligibility'].map((key) => [key, item[key] || ''])),
    starts_at: toLocalInput(item.starts_at), ends_at: toLocalInput(item.ends_at),
    registration_opens_at: toLocalInput(item.registration_opens_at), registration_deadline: toLocalInput(item.registration_deadline),
    topics: (item.topics || []).join(', '), agenda: (item.agenda || []).join('\n'),
    eligible_departments: (item.eligible_departments || []).join(', '), eligible_years: (item.eligible_years || []).join(', '),
    max_participants: item.max_participants ? String(item.max_participants) : '',
    certificate_available: Boolean(item.certificate_available), is_published: Boolean(item.is_published),
  }
}

function Poster({ item, className = 'hackathon-listing-banner' }) {
  return item.banner_download
    ? <img className={className} src={item.banner_download} alt={`${item.title} poster`} loading="lazy" />
    : <div className={`${className} hackathon-listing-banner-placeholder`}>SLTC BOOTCAMP</div>
}

// Create or edit a bootcamp. Editing keeps registrations, attendance and certificates;
// the server refuses changes that would rewrite history (see BootcampDetailView).
function BootcampForm({ bootcamp, onCancel, onSaved }) {
  const [form, setForm] = useState(() => (bootcamp ? formFromBootcamp(bootcamp) : EMPTY_FORM))
  const [poster, setPoster] = useState(null)
  const [preview, setPreview] = useState('')
  const [removePoster, setRemovePoster] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const set = (key, value) => setForm((current) => ({ ...current, [key]: value }))

  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])

  function choosePoster(file) {
    if (preview) URL.revokeObjectURL(preview)
    if (!file) { setPoster(null); setPreview(''); return }
    if (file.size > 5 * 1024 * 1024) { setError('Poster images must be 5 MB or smaller.'); return }
    if (!/\.(png|jpe?g|webp)$/i.test(file.name)) { setError('Upload the poster as a PNG, JPG or WebP image.'); return }
    setError('')
    setPoster(file)
    setRemovePoster(false)
    setPreview(URL.createObjectURL(file))
  }

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    const split = (value, separator) => value.split(separator).map((item) => item.trim()).filter(Boolean)
    const payload = {
      ...form,
      topics: split(form.topics, ','), agenda: split(form.agenda, '\n'),
      eligible_departments: split(form.eligible_departments, ','), eligible_years: split(form.eligible_years, ','),
      max_participants: form.max_participants ? Number(form.max_participants) : null,
      starts_at: new Date(form.starts_at).toISOString(), ends_at: new Date(form.ends_at).toISOString(),
      registration_opens_at: form.registration_opens_at ? new Date(form.registration_opens_at).toISOString() : null,
      registration_deadline: form.registration_deadline ? new Date(form.registration_deadline).toISOString() : null,
    }
    if (bootcamp) {
      const unchanged = (key) => (payload[key] || null) === (bootcamp[key] ? new Date(bootcamp[key]).toISOString() : null)
      // Dates of a finished bootcamp cannot change; don't resend them if untouched.
      ;['starts_at', 'ends_at'].forEach((key) => { if (unchanged(key)) delete payload[key] })
      if (removePoster) payload.remove_banner = true
    }
    try {
      let saved
      if (!bootcamp && poster) {
        const data = new FormData()
        Object.entries(payload).forEach(([key, value]) => {
          if (Array.isArray(value)) value.forEach((item) => data.append(key, item))
          else if (value !== null && value !== undefined) data.append(key, String(value))
        })
        data.append('banner', poster)
        saved = await portalApi('/api/bootcamps/', { method: 'POST', body: data })
      } else {
        saved = await portalApi(bootcamp ? `/api/bootcamps/${bootcamp.id}/` : '/api/bootcamps/', { method: bootcamp ? 'PATCH' : 'POST', body: JSON.stringify(payload) })
        if (bootcamp && poster) {
          const data = new FormData()
          data.append('banner', poster)
          saved = await portalApi(`/api/bootcamps/${bootcamp.id}/`, { method: 'PATCH', body: data })
        }
      }
      onSaved(saved, bootcamp ? 'Bootcamp updated. Registrations and attendance were kept.' : 'Bootcamp created.')
    } catch (saveError) {
      setError(saveError.message || 'The bootcamp could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  const currentPoster = preview || (!removePoster && bootcamp?.banner_download) || ''
  const finished = bootcamp && bootcamp.ends_at && new Date(bootcamp.ends_at) < new Date()
  return (
    <form className="ep-section" onSubmit={submit}>
      <div className="ep-head"><div><span className="portal-kicker">{bootcamp ? 'EDIT BOOTCAMP' : 'NEW BOOTCAMP'}</span><h3>{bootcamp ? bootcamp.title : 'Create a bootcamp'}</h3></div></div>
      {bootcamp && <div className="ep-alert warning"><span>Registrations, attendance, feedback and certificates are kept. Capacity cannot drop below approved participants{finished ? ', and this finished bootcamp’s dates are locked' : ''}.</span></div>}
      <div className="ep-field">Poster <small className="ep-muted">16:9 landscape (e.g. 1600 × 900) · PNG, JPG or WebP</small>
        <div className="ep-actions" style={{ alignItems: 'flex-start' }}>
          {currentPoster ? <img src={currentPoster} alt="Poster preview" style={{ width: 240, maxWidth: '100%', aspectRatio: '16 / 9', objectFit: 'contain', background: '#f4f1ea', borderRadius: 10 }} /> : <div className="ep-poster" style={{ width: 240, maxWidth: '100%' }}><div className="ep-poster-empty"><Award size={22} />NO POSTER</div></div>}
          <div className="ep-actions">
            <label className="portal-secondary-button" style={{ position: 'relative', overflow: 'hidden', cursor: 'pointer' }}>
              {currentPoster ? 'Replace poster' : 'Upload poster'}
              <input type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => choosePoster(event.target.files?.[0] || null)} style={{ position: 'absolute', inset: 0, opacity: 0, cursor: 'pointer' }} />
            </label>
            {bootcamp?.banner_download && !poster && <button type="button" className="portal-small-button" onClick={() => setRemovePoster(!removePoster)}>{removePoster ? 'Keep poster' : 'Remove poster'}</button>}
            {poster && <button type="button" className="portal-small-button" onClick={() => choosePoster(null)}>Discard new poster</button>}
          </div>
        </div>
        <small>PNG, JPG or WebP, up to 5 MB. Shown on bootcamp cards and details.</small>
      </div>
      <div className="ep-grid-2">
        {[
          ['title', 'Bootcamp title', 'text', true], ['short_description', 'Short description', 'text', false],
          ['instructor', 'Instructor', 'text', false], ['venue_or_mode', 'Venue or meeting link', 'text', true],
          ['starts_at', 'Starts', 'datetime-local', true], ['ends_at', 'Ends', 'datetime-local', true],
          ['registration_opens_at', 'Registration opens', 'datetime-local', false], ['registration_deadline', 'Registration deadline', 'datetime-local', false],
          ['max_participants', 'Maximum participants', 'number', false],
        ].map(([key, label, type, required]) => (
          <label className="ep-field" key={key}>{label}
            <input type={type} required={required} min={type === 'number' ? 1 : undefined} value={form[key]} disabled={finished && ['starts_at', 'ends_at'].includes(key)} onChange={(event) => set(key, event.target.value)} />
          </label>
        ))}
        <label className="ep-field">Eligible departments (comma separated)<input value={form.eligible_departments} onChange={(event) => set('eligible_departments', event.target.value)} /></label>
        <label className="ep-field">Eligible study years (comma separated)<input value={form.eligible_years} onChange={(event) => set('eligible_years', event.target.value)} /></label>
        <label className="ep-field">Topics (comma separated)<input value={form.topics} onChange={(event) => set('topics', event.target.value)} /></label>
      </div>
      <label className="ep-field">Full description<textarea rows={4} required value={form.description} onChange={(event) => set('description', event.target.value)} /></label>
      <label className="ep-field">Agenda (one item per line)<textarea rows={4} value={form.agenda} onChange={(event) => set('agenda', event.target.value)} /></label>
      <label className="ep-field">Eligibility criteria<textarea rows={2} value={form.eligibility} onChange={(event) => set('eligibility', event.target.value)} /></label>
      <div className="ep-actions">
        <label className="ep-check"><input type="checkbox" checked={form.certificate_available} onChange={(event) => set('certificate_available', event.target.checked)} /> Certificate available</label>
        <label className="ep-check"><input type="checkbox" checked={form.is_published} onChange={(event) => set('is_published', event.target.checked)} /> Published to students</label>
      </div>
      {error && <div className="ep-alert error" role="alert"><span>{error}</span></div>}
      <div className="ep-actions" style={{ justifyContent: 'flex-end' }}>
        <button type="button" className="portal-secondary-button" disabled={busy} onClick={onCancel}>Cancel</button>
        <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Saving…' : bootcamp ? 'Save changes' : 'Create bootcamp'}</button>
      </div>
    </form>
  )
}

const LEAD_SECTIONS = [
  ['overview', 'Overview', BarChart3], ['details', 'Details', FileText], ['participants', 'Registered Participants', UsersRound],
  ['attendance', 'Attendance', QrCode], ['quizzes', 'Classroom Quizzes', ListChecks], ['feedback', 'Feedback', MessageSquareQuote],
  ['certificates', 'Certificates', Award],
]

// Everything a lead manages for one bootcamp, in sections.
function BootcampManager({ bootcamp, registrations, legacyFeedback, busy, onUpdateRegistration, onBack, onReload }) {
  const [section, setSection] = useState('overview')
  const [refreshKey, setRefreshKey] = useState(0)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [filter, setFilter] = useState({ search: '', status: 'all' })
  const rows = registrations.filter((row) => row.bootcamp.id === bootcamp.id)
  const counts = { approved: rows.filter((row) => row.status === 'approved').length, pending: rows.filter((row) => row.status === 'pending').length }
  const [stateLabel] = STATE_BADGE[bootcampState(bootcamp)]
  const shownRows = rows.filter((row) => {
    if (filter.status !== 'all' && row.status !== filter.status) return false
    const query = filter.search.trim().toLowerCase()
    return !query || [row.user.full_name, row.student_name, row.college_id, row.user.email, row.department].some((value) => String(value || '').toLowerCase().includes(query))
  })
  const legacy = (legacyFeedback || []).filter((row) => row.bootcamp?.id === bootcamp.id)

  async function remove() {
    if (!window.confirm(`Delete ${bootcamp.title}? This cannot be undone.`)) return
    try {
      await portalApi(`/api/bootcamps/${bootcamp.id}/`, { method: 'DELETE' })
      await onReload()
      onBack('Bootcamp deleted.')
    } catch (deleteError) {
      setError(deleteError.message || 'The bootcamp could not be deleted.')
    }
  }

  return (
    <section className="hackathon-workspace">
      <button type="button" className="portal-secondary-button hackathon-management-back" onClick={() => onBack()}><ArrowLeft size={16} /> Back to Bootcamps</button>
      <header className="hackathon-management-header">
        <Poster item={bootcamp} className="hackathon-management-banner" />
        <div className="hackathon-management-content">
          <div className="hackathon-management-summary">
            <div className="hackathon-management-title">
              <span className="portal-kicker">BOOTCAMP MANAGEMENT</span>
              <h2>{bootcamp.title}</h2>
              <StatusBadge status={bootcamp.is_published ? bootcampState(bootcamp) : 'unpublished'} label={bootcamp.is_published ? stateLabel : 'Unpublished'} />
              {(bootcamp.short_description || bootcamp.description) && <p>{bootcamp.short_description || bootcamp.description}</p>}
            </div>
            <div className="hackathon-management-facts">
              <span><strong>{counts.approved}</strong><small>Approved</small></span>
              <span><strong>{counts.pending}</strong><small>Pending</small></span>
              <span><strong>{bootcamp.max_participants || '∞'}</strong><small>Capacity</small></span>
            </div>
          </div>
          <div className="hackathon-management-meta">
            <span><strong>Dates</strong>{formatDate(bootcamp.starts_at)} – {formatDate(bootcamp.ends_at)}</span>
            <span><strong>Venue</strong>{bootcamp.venue_or_mode || 'To be announced'}</span>
            <span><strong>Instructor</strong>{bootcamp.instructor || 'To be announced'}</span>
          </div>
          <div className="hackathon-management-actions">
            <button type="button" className="portal-secondary-button" onClick={() => setSection('details')}>Edit Bootcamp</button>
            <button type="button" className="portal-secondary-button hackathon-delete-action" disabled={rows.length > 0} title={rows.length ? 'Bootcamps with registrations cannot be deleted.' : ''} onClick={remove}>Delete Bootcamp</button>
          </div>
        </div>
      </header>
      <nav className="hackathon-workspace-tabs course-tabs" aria-label="Bootcamp sections">
        {LEAD_SECTIONS.map(([key, label, Icon]) => (
          <button type="button" key={key} className={section === key ? 'active' : ''} aria-current={section === key ? 'page' : undefined} onClick={() => { setSection(key); setNotice(''); setError('') }}>
            <Icon size={15} /><span>{label}</span>
          </button>
        ))}
      </nav>
      {(notice || error) && <div className={`ep-alert ${error ? 'error' : 'success'}`} role="status"><span>{error || notice}</span><button type="button" onClick={() => { setNotice(''); setError('') }}><X size={14} /></button></div>}

      <div className="ep-stack" key={section}>
        {section === 'overview' && (
          <>
            <section className="ep-section">
              <span className="portal-kicker">OVERVIEW</span>
              <p>{bootcamp.description}</p>
              <div className="ep-grid-2">
                <div><h4>Topics</h4><p>{bootcamp.topics?.length ? bootcamp.topics.join(', ') : 'Not listed'}</p></div>
                <div><h4>Registration</h4><p>{bootcamp.registration_deadline ? `Closes ${formatDate(bootcamp.registration_deadline)}` : 'Open until the bootcamp starts'}</p></div>
                <div><h4>Eligibility</h4><p>{bootcamp.eligibility || [bootcamp.eligible_departments?.join(', '), bootcamp.eligible_years?.length ? `Years ${bootcamp.eligible_years.join(', ')}` : ''].filter(Boolean).join(' · ') || 'Open to all students'}</p></div>
                <div><h4>Certificate</h4><p>{bootcamp.certificate_available ? 'Issued to students with enough verified attendance' : 'Not offered'}</p></div>
              </div>
            </section>
            <AttendanceOverview bootcampId={bootcamp.id} refreshKey={refreshKey} />
          </>
        )}
        {section === 'details' && (
          <BootcampForm key={bootcamp.updated_at} bootcamp={bootcamp} onCancel={() => setSection('overview')} onSaved={async (_saved, message) => { await onReload(); setNotice(message); setSection('overview') }} />
        )}
        {section === 'participants' && (
          <section className="ep-section">
            <div className="ep-head"><div><span className="portal-kicker">REGISTERED PARTICIPANTS</span><h3>{rows.length} registration{rows.length === 1 ? '' : 's'}</h3><p className="ep-small">This list refreshes automatically.</p></div></div>
            <div className="ep-filters">
              <input type="search" placeholder="Search name, ID, email or department" value={filter.search} onChange={(event) => setFilter({ ...filter, search: event.target.value })} aria-label="Search registrations" />
              <select value={filter.status} onChange={(event) => setFilter({ ...filter, status: event.target.value })} aria-label="Filter by status">
                <option value="all">All statuses</option><option value="pending">Pending</option><option value="approved">Approved</option><option value="rejected">Rejected</option>
              </select>
            </div>
            {shownRows.length ? (
              <div className="ep-table-wrap"><table className="ep-table">
                <thead><tr><th>Student</th><th>Department</th><th>Year</th><th>Contact</th><th>Status</th><th>Actions</th></tr></thead>
                <tbody>{shownRows.map((row) => (
                  <tr key={row.id}>
                    <td><strong>{row.student_name || row.user.full_name}</strong><small>{row.college_id || row.user.username}</small></td>
                    <td>{row.department || '—'}</td><td>{row.year_of_study || '—'}</td>
                    <td>{row.user.email}{row.phone_number && <small>{row.phone_number}</small>}</td>
                    <td><StatusBadge className="ep-badge" status={row.status} /></td>
                    <td><div className="ep-actions">
                      <button type="button" className="portal-small-button" disabled={busy || row.status === 'approved'} onClick={() => onUpdateRegistration(row, { status: 'approved' })}>Approve</button>
                      <button type="button" className="portal-small-button" disabled={busy || row.status === 'rejected'} onClick={() => onUpdateRegistration(row, { status: 'rejected' })}>Reject</button>
                    </div></td>
                  </tr>
                ))}</tbody>
              </table></div>
            ) : <div className="portal-empty"><strong>No registrations {rows.length ? 'match' : 'yet'}</strong><p>{rows.length ? 'Change the search or filter.' : 'Student registrations for this bootcamp appear here.'}</p></div>}
          </section>
        )}
        {section === 'attendance' && (
          <>
            <SessionManager bootcampId={bootcamp.id} focus="attendance" onChanged={() => setRefreshKey((value) => value + 1)} />
            <AttendanceOverview bootcampId={bootcamp.id} refreshKey={refreshKey} />
          </>
        )}
        {section === 'quizzes' && <SessionManager bootcampId={bootcamp.id} focus="quizzes" onChanged={() => setRefreshKey((value) => value + 1)} />}
        {section === 'feedback' && (
          <>
            <FeedbackManager key={bootcamp.id} basePath={`/api/bootcamps/${bootcamp.id}/feedback/`} eventTitle={bootcamp.title} participantsLabel="Approved participants" exportName={`bootcamp-${bootcamp.id}-feedback.csv`} />
            {legacy.length > 0 && (
              <section className="ep-section">
                <span className="portal-kicker">EARLIER RATINGS</span>
                <h4>Responses to the previous fixed rating form</h4>
                <div className="ep-answer-list">{legacy.map((row) => (
                  <article key={row.id}><strong>{row.user.full_name} · <Star size={13} fill="currentColor" /> {row.overall_rating}/5</strong><p>{row.comments || 'No written feedback.'}</p><small className="ep-small">{formatDate(row.created_at)}</small></article>
                ))}</div>
              </section>
            )}
          </>
        )}
        {section === 'certificates' && <BootcampCertificates bootcamp={bootcamp} onChanged={onReload} />}
      </div>
    </section>
  )
}

function BootcampDetails({ bootcamp, registration, onBack, onRegister }) {
  const closed = bootcamp.registration_deadline && new Date(bootcamp.registration_deadline) < new Date()
  return (
    <section className="ep-section">
      <button className="portal-secondary-button" style={{ width: 'fit-content' }} type="button" onClick={onBack}><ArrowLeft size={15} /> Back to bootcamps</button>
      {bootcamp.banner_download ? <img className="ep-detail-poster" src={bootcamp.banner_download} alt={`${bootcamp.title} poster`} /> : <div className="ep-poster ep-detail-poster-frame" style={{ borderRadius: 14 }}><div className="ep-poster-empty"><Award size={30} />SLTC BOOTCAMP</div></div>}
      <div className="ep-head">
        <div><span className="portal-kicker">BOOTCAMP DETAILS</span><h3>{bootcamp.title}</h3></div>
        {registration
          ? <StatusBadge className="ep-badge" status={registration.status} label={registration.status === 'approved' ? 'Registered · approved' : `Registration ${registration.status}`} />
          : <button type="button" className="portal-primary-button" disabled={closed} onClick={onRegister}>{closed ? 'Registration closed' : 'Register now'}</button>}
      </div>
      <p>{bootcamp.description}</p>
      <div className="ep-grid-2">
        <div><h4>Learning topics</h4><p>{bootcamp.topics?.length ? bootcamp.topics.join(', ') : 'To be announced'}</p></div>
        <div><h4>Schedule</h4><p>{formatDate(bootcamp.starts_at)} – {formatDate(bootcamp.ends_at)}</p><p className="ep-small">Registration closes {formatDate(bootcamp.registration_deadline)}</p></div>
        <div><h4>Venue &amp; instructor</h4><p>{bootcamp.venue_or_mode || 'Venue to be announced'}</p><p className="ep-small">{bootcamp.instructor || 'Instructor to be announced'}</p></div>
        <div><h4>Eligibility</h4><p>{bootcamp.eligibility || 'Open to eligible SLTC students.'}</p></div>
      </div>
      {bootcamp.agenda?.length > 0 && <div><h4>Agenda</h4><ul>{bootcamp.agenda.map((item) => <li key={item}>{item}</li>)}</ul></div>}
    </section>
  )
}

export default function BootcampWorkspace({ bootcamps, registrations, activity, certificates, feedback, isLead, user, onReload, onRefreshRegistrations, pendingJoinCode, onJoinCodeUsed }) {
  const [tab, setTab] = useState(isLead ? 'manage' : pendingJoinCode ? 'attendance' : 'explore')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [categoryFilter, setCategoryFilter] = useState('all')
  const [selected, setSelected] = useState(null)
  const [managingId, setManagingId] = useState(null)
  const [registerFor, setRegisterFor] = useState(null)
  const [registrationForm, setRegistrationForm] = useState({
    student_name: user?.full_name || '', email: user?.email || '', college_id: '',
    department: '', year_of_study: '', phone_number: '',
  })
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const myRegistrations = activity?.bootcamps || []
  const approvedRegistrations = myRegistrations.filter((row) => row.status === 'approved')
  const registrationFor = (bootcampId) => myRegistrations.find((row) => row.bootcamp.id === bootcampId)
  const managing = managingId ? bootcamps.find((item) => item.id === managingId) : null

  useEffect(() => { if (pendingJoinCode && !isLead) setTab('attendance') }, [pendingJoinCode, isLead])

  const visibleBootcamps = useMemo(() => bootcamps.filter((item) => {
    const query = search.trim().toLowerCase()
    const matchesQuery = !query || [item.title, item.description, item.instructor, item.venue_or_mode].some((value) => value?.toLowerCase().includes(query))
    const matchesCategory = categoryFilter === 'all' || item.topics?.some((topic) => topic.toLowerCase().includes(categoryFilter.toLowerCase()))
    return matchesQuery && matchesCategory && (statusFilter === 'all' || bootcampState(item) === statusFilter)
  }), [bootcamps, search, categoryFilter, statusFilter])
  const categories = useMemo(() => [...new Set(bootcamps.flatMap((item) => item.topics || []).filter(Boolean))], [bootcamps])

  // While a lead looks at registrations, pick up new ones without a page reload.
  // Polling pauses while the browser tab is hidden.
  const watchingRegistrations = isLead && (tab === 'registrations' || (tab === 'manage' && !managing) || Boolean(managing))
  useEffect(() => {
    if (!watchingRegistrations || !onRefreshRegistrations) return undefined
    let inFlight = false
    const refresh = () => {
      if (document.hidden || inFlight) return
      inFlight = true
      Promise.resolve(onRefreshRegistrations()).catch(() => {}).finally(() => { inFlight = false })
    }
    refresh()
    const timer = setInterval(refresh, REGISTRATION_REFRESH_MS)
    const handleVisibility = () => { if (!document.hidden) refresh() }
    document.addEventListener('visibilitychange', handleVisibility)
    return () => { clearInterval(timer); document.removeEventListener('visibilitychange', handleVisibility) }
  }, [watchingRegistrations, onRefreshRegistrations])

  async function reload(message) {
    if (message) setNotice(message)
    setError('')
    await onReload?.()
  }

  async function register() {
    setBusy(true)
    setError('')
    try {
      await portalApi(`/api/bootcamps/${registerFor.id}/register/`, { method: 'POST', body: JSON.stringify(registrationForm) })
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
      await reload(`Registration ${payload.status}.`)
    } catch (actionError) {
      setError(actionError.message || 'The registration could not be updated.')
    } finally {
      setBusy(false)
    }
  }

  const alert = (notice || error) && (
    <div className={`ep-alert ${error ? 'error' : 'success'}`} role="status"><span>{error || notice}</span><button type="button" onClick={() => { setError(''); setNotice('') }} aria-label="Dismiss"><X size={14} /></button></div>
  )

  if (isLead && managing) {
    return (
      <div className="bootcamp-module">
        {alert}
        <BootcampManager
          bootcamp={managing}
          registrations={registrations}
          legacyFeedback={feedback}
          busy={busy}
          onUpdateRegistration={updateRegistration}
          onReload={() => onReload?.()}
          onBack={(message) => { setManagingId(null); if (message) setNotice(message) }}
        />
      </div>
    )
  }

  // Only bootcamp certificates belong here; hackathon and course ones stay in their portals.
  const bootcampCertificates = (certificates || []).filter((certificate) => certificate.bootcamp_id)
  const studentTabs = [['explore', 'Explore'], ['registrations', 'My Registrations'], ['attendance', 'Attendance'], ['feedback', 'Feedback'], ['certificates', 'Certificates']]
  const leadTabs = [['manage', 'Bootcamps'], ['create', 'Create Bootcamp'], ['registrations', 'All Registrations']]

  return (
    <div className="bootcamp-module">
      <nav className="hackathon-workspace-tabs bootcamp-subnav" aria-label="Bootcamp tabs">
        {(isLead ? leadTabs : studentTabs).map(([id, label]) => (
          <button key={id} type="button" className={tab === id ? 'active' : ''} aria-current={tab === id ? 'page' : undefined} onClick={() => { setTab(id); setSelected(null); setError(''); setNotice('') }}>{label}</button>
        ))}
      </nav>
      {alert}

      {(tab === 'explore' || (isLead && tab === 'manage')) && (
        selected && !isLead ? (
          <BootcampDetails bootcamp={selected} registration={registrationFor(selected.id)} onBack={() => setSelected(null)} onRegister={() => setRegisterFor(selected)} />
        ) : (
          <section className="hackathon-workspace">
            {isLead && (
              <div className="ep-stats">
                <article className="ep-stat"><span>Total bootcamps</span><strong>{bootcamps.length}</strong></article>
                <article className="ep-stat"><span>Upcoming</span><strong>{bootcamps.filter((item) => bootcampState(item) === 'upcoming').length}</strong></article>
                <article className="ep-stat"><span>Total registrations</span><strong>{registrations.length}</strong></article>
                <article className="ep-stat gold"><span>Pending review</span><strong>{registrations.filter((row) => row.status === 'pending').length}</strong></article>
              </div>
            )}
            <div className="hackathon-toolbar">
              <label className="portal-search"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search bootcamps" /></label>
              <select className="hackathon-filter" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="Filter by status">
                <option value="all">All statuses</option><option value="upcoming">Upcoming</option><option value="ongoing">Ongoing</option><option value="completed">Completed</option>
              </select>
              <select className="hackathon-filter" value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)} aria-label="Filter by topic">
                <option value="all">All topics</option>{categories.map((category) => <option key={category}>{category}</option>)}
              </select>
            </div>
            {bootcamps.length === 0 ? (
              <div className="portal-empty"><strong>No bootcamps yet</strong><p>{isLead ? 'Create a bootcamp to start taking registrations.' : 'Published bootcamps will appear here.'}</p></div>
            ) : visibleBootcamps.length === 0 ? (
              <div className="portal-empty"><strong>No bootcamps match</strong><p>Change the search or filters.</p></div>
            ) : (
              <div className="hackathon-listing-grid">
                {visibleBootcamps.map((item) => {
                  const count = registrations.filter((row) => row.bootcamp.id === item.id).length
                  const mine = registrationFor(item.id)
                  const closed = item.registration_deadline && new Date(item.registration_deadline) < new Date()
                  const [label] = STATE_BADGE[bootcampState(item)]
                  const seatsLeft = item.max_participants ? Math.max(0, item.max_participants - (item.approved_count || 0)) : null
                  return (
                    <article className={`hackathon-listing-card${isLead ? ' hackathon-lead-listing-card' : ''}`} key={item.id}>
                      <div className="hackathon-listing-banner-wrap">
                        <Poster item={item} />
                        <StatusBadge status={isLead && !item.is_published ? 'unpublished' : bootcampState(item)} label={isLead && !item.is_published ? 'Unpublished' : label} />
                      </div>
                      <div className="hackathon-listing-copy">
                        <h2>{item.title}</h2>
                        <p className="hackathon-listing-description">{item.short_description || item.description}</p>
                        <div className="hackathon-listing-dates">
                          <span><strong><CalendarDays size={13} /> Dates</strong>{formatDate(item.starts_at)} – {formatDate(item.ends_at)}</span>
                          <span><strong><MapPin size={13} /> Venue</strong>{item.venue_or_mode || 'To be announced'}</span>
                        </div>
                        <div className="hackathon-listing-stats">
                          {isLead
                            ? <><span><strong>{count}</strong> registered</span><span><strong>{item.approved_count || 0}</strong> approved</span></>
                            : <span><UsersRound size={13} /> {seatsLeft === null ? 'Open capacity' : `${seatsLeft} seat${seatsLeft === 1 ? '' : 's'} left`}</span>}
                        </div>
                        {isLead
                          ? <button type="button" className="portal-primary-button" onClick={() => { setManagingId(item.id); setNotice(''); setError('') }}>View / Manage</button>
                          : (
                            <div className="ep-actions">
                              <button type="button" className="portal-secondary-button" onClick={() => setSelected(item)}>View details</button>
                              <button type="button" className="portal-primary-button" disabled={Boolean(mine) || closed} onClick={() => setRegisterFor(item)}>{mine ? <><Check size={14} /> Registered</> : closed ? 'Closed' : 'Register'}</button>
                            </div>
                          )}
                      </div>
                    </article>
                  )
                })}
              </div>
            )}
          </section>
        )
      )}

      {tab === 'create' && isLead && (
        <BootcampForm onCancel={() => setTab('manage')} onSaved={async (saved, message) => { await reload(message); setTab('manage'); setManagingId(saved?.id || null) }} />
      )}

      {tab === 'registrations' && isLead && (
        <div className="ep-table-wrap">
          <table className="ep-table"><thead><tr><th>Student</th><th>Bootcamp</th><th>Department</th><th>Year</th><th>Email</th><th>Status</th><th>Actions</th></tr></thead><tbody>
            {registrations.map((row) => (
              <tr key={row.id}>
                <td><strong>{row.user.full_name}</strong><small>{row.college_id || row.user.username}</small></td>
                <td>{row.bootcamp.title}</td><td>{row.department || '—'}</td><td>{row.year_of_study || '—'}</td><td>{row.user.email}</td>
                <td><StatusBadge className="ep-badge" status={row.status} /></td>
                <td><div className="ep-actions">
                  <button type="button" className="portal-small-button" onClick={() => updateRegistration(row, { status: 'approved' })} disabled={busy || row.status === 'approved'}>Approve</button>
                  <button type="button" className="portal-small-button" onClick={() => updateRegistration(row, { status: 'rejected' })} disabled={busy || row.status === 'rejected'}>Reject</button>
                </div></td>
              </tr>
            ))}
          </tbody></table>
          {!registrations.length && <div className="portal-empty"><strong>No registrations yet</strong><p>Student registrations appear here as they arrive.</p></div>}
        </div>
      )}

      {tab === 'registrations' && !isLead && (
        <div className="ep-stack">
          {myRegistrations.length ? myRegistrations.map((row) => (
            <article className="ep-session-row" key={row.id}>
              <div><span className="portal-kicker">REGISTRATION</span><strong style={{ color: '#102a52', fontSize: 18 }}>{row.bootcamp.title}</strong><span className="ep-small">Registered {formatDate(row.created_at)} · {formatDate(row.bootcamp.starts_at)} – {formatDate(row.bootcamp.ends_at)}</span></div>
              <div className="ep-actions">
                <StatusBadge className="ep-badge" status={row.status} />
                {row.certificate_eligible && <StatusBadge className="ep-badge" status="eligible" label="Certificate eligible" />}
                {row.status === 'approved' && <button type="button" className="portal-primary-button" onClick={() => setTab('attendance')}><QrCode size={15} /> Attendance</button>}
                {row.status === 'pending' && <span className="ep-small">Attendance opens after approval</span>}
              </div>
            </article>
          )) : <div className="portal-empty"><strong>No registrations yet</strong><p>Register for a bootcamp from Explore.</p></div>}
        </div>
      )}

      {tab === 'attendance' && !isLead && (
        approvedRegistrations.length || pendingJoinCode
          ? <StudentAttendance pendingJoinCode={pendingJoinCode} onJoinCodeUsed={onJoinCodeUsed} />
          : <div className="portal-empty"><QrCode size={22} /><strong>Attendance opens after approval</strong><p>Once a lead approves your bootcamp registration, join its sessions here.</p></div>
      )}

      {tab === 'feedback' && !isLead && (
        <div className="ep-stack">
          {approvedRegistrations.length
            ? approvedRegistrations.map((row) => <FeedbackFormCard key={row.bootcamp.id} basePath={`/api/bootcamps/${row.bootcamp.id}/feedback/`} eventTitle={row.bootcamp.title} />)
            : <div className="portal-empty"><ClipboardList size={22} /><strong>No feedback forms yet</strong><p>Feedback forms for bootcamps you take part in appear here.</p></div>}
        </div>
      )}

      {tab === 'certificates' && !isLead && (
        bootcampCertificates.length ? (
          <div className="ep-card-grid">{bootcampCertificates.map((certificate) => (
            <article className="ep-section" key={certificate.id}>
              <span className="portal-kicker">BOOTCAMP CERTIFICATE</span>
              <h4>{certificate.event_name}</h4>
              <p className="ep-small">{certificate.recipient_name} · <CertificateIdLink certificate={certificate} /></p>
              <a className="portal-primary-button" href={`/api/general-certificates/${certificate.id}/download/`} target="_blank" rel="noreferrer"><Download size={15} /> Download</a>
            </article>
          ))}</div>
        ) : <div className="portal-empty"><Award size={22} /><strong>No certificates yet</strong><p>Bootcamp certificates are issued to students with the required verified attendance.</p></div>
      )}

      {registerFor && (
        <div className="ep-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setRegisterFor(null) }}>
          <form className="ep-modal" role="dialog" aria-modal="true" aria-label="Bootcamp registration" onSubmit={(event) => { event.preventDefault(); register() }}>
            <div className="ep-modal-head"><div><span className="portal-kicker">REGISTRATION</span><h2>{registerFor.title}</h2></div><button type="button" className="ep-icon-button" onClick={() => setRegisterFor(null)} aria-label="Close"><X size={17} /></button></div>
            {error && <div className="ep-alert error" role="alert"><span>{error}</span></div>}
            <div className="ep-grid-2">
              {['student_name', 'email', 'college_id', 'department', 'year_of_study', 'phone_number'].map((key) => (
                <label className="ep-field" key={key}>{{ student_name: 'Full name', email: 'Email', college_id: 'College ID / Roll number', department: 'Department', year_of_study: 'Year of study', phone_number: 'Phone number' }[key]}
                  <input required type={key === 'email' ? 'email' : key === 'phone_number' ? 'tel' : 'text'} value={registrationForm[key]} onChange={(event) => setRegistrationForm((current) => ({ ...current, [key]: event.target.value }))} />
                </label>
              ))}
            </div>
            <div className="ep-actions" style={{ justifyContent: 'flex-end' }}>
              <button type="button" className="portal-secondary-button" onClick={() => setRegisterFor(null)}>Cancel</button>
              <button className="portal-primary-button" type="submit" disabled={busy}>{busy ? 'Submitting…' : 'Submit registration'}</button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
