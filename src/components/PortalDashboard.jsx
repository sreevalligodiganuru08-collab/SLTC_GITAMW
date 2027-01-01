import { useCallback, useEffect, useMemo, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import {
  ArrowUpRight,
  Bell,
  BookOpen,
  CalendarDays,
  Check,
  ChevronDown,
  CircleHelp,
  ClipboardList,
  ArrowLeft,
  DoorOpen,
  GraduationCap,
  LayoutDashboard,
  Megaphone,
  Menu,
  Plus,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  Target,
  UsersRound,
  X,
  Award,
} from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import { portalApi } from '../lib/portalApi.js'
import HackathonWorkspace from './HackathonWorkspace.jsx'
import CertificateWorkspace from './CertificateWorkspace.jsx'
import CourseWorkspace from './courses/CourseWorkspace.jsx'
import CourseEditor from './courses/CourseEditor.jsx'
import BootcampWorkspace from './BootcampWorkspace.jsx'
import { PushPrompt, PushToasts } from './notifications/PushCenter.jsx'
import { NotificationBell } from './notifications/NotificationBell.jsx'
import HackathonCountdowns from './HackathonCountdowns.jsx'
import StatusBadge from './StatusBadge.jsx'
import CertificateTemplates from './certificates/CertificateTemplates.jsx'

const studentNavigation = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, intro: 'Your learning, activities and community updates.' },
  { id: 'courses', label: 'Courses', icon: BookOpen, intro: 'Your courses, with curriculum, tests and tasks.' },
  { id: 'bootcamps', label: 'Bootcamps', icon: GraduationCap, intro: 'Register for bootcamps and track your attendance.' },
  { id: 'hackathons', label: 'Hackathons', icon: Sparkles, intro: 'Join hackathons, manage your team and submit your work.' },
  { id: 'mentoring', label: 'Mentoring & Training', icon: UsersRound, intro: 'Mentoring and training sessions from the SLTC team.' },
  { id: 'activity', label: 'My Activity', icon: ClipboardList, intro: 'Everything you have registered for, in one place.' },
  { id: 'certificates', label: 'My Certificates', icon: Award, intro: 'Certificates published to you by SLTC.' },
  { id: 'profile', label: 'My Profile', icon: Settings2, intro: '' },
]

const leadNavigation = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, intro: 'Community learning at a glance.' },
  { id: 'courses', label: 'Courses', icon: BookOpen, intro: 'Create courses, publish curriculum and review student work.' },
  { id: 'bootcamps', label: 'Bootcamps', icon: GraduationCap, intro: 'Run bootcamps, attendance and participation certificates.' },
  { id: 'hackathons', label: 'Hackathons', icon: Sparkles, intro: 'Run hackathons from registration to results and certificates.' },
  { id: 'mentoring', label: 'Mentoring & Training', icon: UsersRound, intro: 'Schedule mentoring and training sessions.' },
  { id: 'students', label: 'Students', icon: UsersRound, intro: 'Student registrations and participation across activities.' },
  { id: 'announcements', label: 'Announcements', icon: Megaphone, intro: 'Updates you publish to every student.' },
  { id: 'certificate-templates', label: 'Certificate Templates', icon: Award, intro: 'One library of certificate designs for courses, bootcamps and hackathons.' },
  { id: 'analytics', label: 'Analytics', icon: Target, intro: 'Registrations, participation and evaluation trends.' },
  { id: 'profile', label: 'My Profile', icon: Settings2, intro: '' },
]

const emptyData = {
  courses: [],
  bootcamps: [],
  hackathons: [],
  mentoring: [],
  announcements: [],
  activity: { courses: [], bootcamps: [], hackathons: [], mentoring: [] },
  analytics: {},
  students: [],
  enrollments: [],
  bootcampRegistrations: [],
  bootcampFeedback: [],
  mentoringRegistrations: [],
  hackathonRegistrations: [],
  hackathonSubmissions: [],
  certificates: [],
}

const resourceLabels = {
  courses: 'Course',
  bootcamps: 'Bootcamp',
  hackathons: 'Hackathon',
  mentoring: 'Training session',
  announcements: 'Announcement',
}

function formatDate(value) {
  if (!value) return 'Date to be announced'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Date to be announced'
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

function toLocalDateTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset())
  return date.toISOString().slice(0, 16)
}

function normalizeScoreBreakdown(value) {
  if (typeof value === 'string') {
    try { value = JSON.parse(value) } catch { return {} }
  }
  return value && typeof value === 'object' && !Array.isArray(value) ? value : {}
}

function summarizeActivity(activity) {
  return [
    { key: 'courses', label: 'Courses', value: activity.courses.length, icon: BookOpen },
    { key: 'bootcamps', label: 'Bootcamps', value: activity.bootcamps.length, icon: GraduationCap },
    { key: 'hackathons', label: 'Hackathons', value: activity.hackathons.length, icon: Sparkles },
    { key: 'mentoring', label: 'Training sessions', value: activity.mentoring.length, icon: UsersRound },
  ]
}

function EmptyState({ title, detail }) {
  return (
    <div className="portal-empty">
      <span className="portal-empty-icon"><CircleHelp size={20} /></span>
      <strong>{title}</strong>
      <p>{detail}</p>
    </div>
  )
}

function AdminItemForm({ type, item, onSave, onCancel, busy }) {
  const fields = useMemo(() => {
    const common = [
      { key: 'title', label: 'Title', required: true },
      { key: type === 'announcements' ? 'body' : 'description', label: type === 'announcements' ? 'Announcement' : 'Description', kind: 'textarea', required: true },
    ]
    if (type === 'courses') {
      common.push({ key: 'resources', label: 'Learning resource URLs (one per line)', kind: 'textarea' })
    }
    if (type === 'bootcamps') {
      common.push(
        { key: 'starts_at', label: 'Starts at', kind: 'datetime', required: true },
        { key: 'ends_at', label: 'Ends at', kind: 'datetime', required: true },
        { key: 'registration_deadline', label: 'Registration deadline', kind: 'datetime' },
      )
    }
    if (type === 'mentoring') {
      common.push(
        { key: 'starts_at', label: 'Starts at', kind: 'datetime', required: true },
        { key: 'location', label: 'Location or meeting link' },
      )
    }
    return common
  }, [type])

  const initialValues = () => ({
    title: item?.title || '',
    description: item?.description || '',
    body: item?.body || '',
    starts_at: toLocalDateTime(item?.starts_at),
    ends_at: toLocalDateTime(item?.ends_at),
    registration_deadline: toLocalDateTime(item?.registration_deadline),
    location: item?.location || '',
    resources: (item?.resources || []).join('\n'),
    is_published: item?.is_published || false,
  })

  const [values, setValues] = useState(initialValues)
  const [formError, setFormError] = useState('')
  const update = (key, value) => setValues((current) => ({ ...current, [key]: value }))
  const submit = (event) => {
    event.preventDefault()
    setFormError('')
    try {
      const payload = { ...values }
      const asIso = (value, label, required = false) => {
        if (!value) {
          if (required) throw new Error(`${label} is required.`)
          return null
        }
        const date = new Date(value)
        if (Number.isNaN(date.getTime())) throw new Error(`${label} must be a valid date and time.`)
        return date.toISOString()
      }
      if (type === 'bootcamps') {
        payload.starts_at = asIso(values.starts_at, 'Start time', true)
        payload.ends_at = asIso(values.ends_at, 'End time', true)
        payload.registration_deadline = asIso(values.registration_deadline, 'Registration deadline')
        if (new Date(payload.ends_at) <= new Date(payload.starts_at)) {
          throw new Error('The end time must be after the start time.')
        }
        if (payload.registration_deadline && new Date(payload.registration_deadline) > new Date(payload.starts_at)) {
          throw new Error('Registration must close before the event starts.')
        }
      }
      if (type === 'mentoring') payload.starts_at = asIso(values.starts_at, 'Start time', true)
      if (type === 'courses') {
        payload.resources = payload.resources.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
      }
      onSave(payload)
    } catch (validationError) {
      setFormError(validationError.message)
    }
  }

  return (
    <form className="portal-editor" onSubmit={submit}>
      <div className="portal-editor-heading">
        <div>
          <span className="portal-kicker">{item ? 'UPDATE' : 'CREATE'} {resourceLabels[type].toUpperCase()}</span>
          <h3>{item ? 'Edit details' : `New ${resourceLabels[type].toLowerCase()}`}</h3>
        </div>
        <button type="button" className="portal-icon-button" onClick={onCancel} aria-label="Close editor">
          <X size={18} />
        </button>
      </div>
      <div className="portal-editor-grid">
        {fields.map((field) => (
          <label key={field.key} className={field.kind === 'textarea' ? 'portal-editor-wide' : ''}>
            {field.label}
            {field.kind === 'textarea' ? (
              <textarea
                rows={field.key === 'description' || field.key === 'body' ? 3 : 4}
                required={field.required}
                value={values[field.key]}
                onChange={(event) => update(field.key, event.target.value)}
              />
            ) : field.kind === 'checkbox' ? (
              <input type="checkbox" checked={Boolean(values[field.key])} onChange={(event) => update(field.key, event.target.checked)} />
            ) : (
              <input
                type={field.kind === 'datetime' ? 'datetime-local' : field.kind === 'number' ? 'number' : 'text'}
                min={field.kind === 'number' ? 1 : undefined}
                required={field.required}
                value={values[field.key]}
                onChange={(event) => update(field.key, event.target.value)}
              />
            )}
          </label>
        ))}
        <label className="portal-publish-toggle">
          <input
            type="checkbox"
            checked={values.is_published}
            onChange={(event) => update('is_published', event.target.checked)}
          />
          Publish for students
        </label>
      </div>
      <div className="portal-editor-actions">
        <button type="button" className="portal-secondary-button" onClick={onCancel}>Cancel</button>
        <button type="submit" className="portal-primary-button" disabled={busy}>
          {busy ? 'Saving…' : item ? 'Save changes' : 'Create'}
        </button>
      </div>
      {formError && <p className="portal-error" role="alert">{formError}</p>}
    </form>
  )
}

const hackathonSteps = ['Basic information', 'Participation', 'Rules & rewards', 'Problem statement setup', 'Round builder', 'Review']
const allowedRoundTypes = ['.pdf', '.zip', '.docx', '.pptx', '.xlsx', '.png', '.jpg', '.txt', '.py', '.js']

function emptyRound() {
  return { name: '', starts_at: '', ends_at: '', submission_deadline: '', description: '', submission_instructions: '', max_upload_mb: 10, allowed_file_types: ['.pdf', '.zip'], submission_fields: [{ key: 'project_description', label: 'Project description', type: 'text', required: true, max_length: 3000 }, { key: 'project_link', label: 'Project URL', type: 'url', required: false }], evaluation_criteria: [{ name: '', max_score: 10 }] }
}

function HackathonBuilder({ item, onSave, onCancel, busy }) {
  const [step, setStep] = useState(0)
  const [dirty, setDirty] = useState(false)
  const [banner, setBanner] = useState(null)
  const [bannerPreview, setBannerPreview] = useState('')
  const [bannerInputKey, setBannerInputKey] = useState(0)
  useEffect(() => {
    if (!banner) { setBannerPreview(''); return undefined }
    const url = URL.createObjectURL(banner)
    setBannerPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [banner])
  const [domainDraft, setDomainDraft] = useState('')
  const [values, setValues] = useState(() => ({
    title: item?.title || '', short_description: item?.short_description || '', description: item?.description || '', theme: item?.theme || '',
    domain_selection_mode: item?.domain_selection_mode || 'single',
    domains: (item?.domains || []).map((domain) => typeof domain === 'string' ? domain : domain.name),
    venue_or_mode: item?.venue_or_mode || '', starts_at: toLocalDateTime(item?.starts_at),
    problem_statement_reveal_at: toLocalDateTime(item?.problem_statement_reveal_at),
    ends_at: toLocalDateTime(item?.ends_at), registration_opens_at: toLocalDateTime(item?.registration_opens_at),
    registration_deadline: toLocalDateTime(item?.registration_deadline), allow_solo: item?.allow_solo ?? true,
    allow_teams: item?.allow_teams ?? true, min_team_size: item?.min_team_size ?? 2,
    max_team_size: item?.max_team_size ?? 5, registration_limit: item?.registration_limit ?? '',
    registration_fee_enabled: item?.registration_fee_enabled ?? false,
    registration_fee_per_person: item?.registration_fee_per_person ?? '',
    solo_registration_fee: item?.solo_registration_fee ?? '',
    allow_team_changes_after_deadline: item?.allow_team_changes_after_deadline || false,
    eligibility: item?.eligibility || '', participant_requirements: item?.participant_requirements || '', prize_details: item?.prize_details || '', rules: item?.rules || '',
    problem_statements: (item?.problem_statements || []).map((text) => ({ text })),
    rounds: (item?.rounds || []).map((round) => ({ ...emptyRound(), ...round,
      starts_at: toLocalDateTime(round.starts_at), ends_at: toLocalDateTime(round.ends_at),
      submission_deadline: toLocalDateTime(round.submission_deadline),
      evaluation_criteria: round.evaluation_criteria?.length ? round.evaluation_criteria : [{ name: '', max_score: 10 }],
      allowed_file_types: round.allowed_file_types || ['.pdf', '.zip'], submission_fields: round.submission_fields || [],
    })),
    is_published: item?.is_published || false, results_published: item?.results_published || false,
  }))

  useEffect(() => {
    if (!dirty) return undefined
    const warn = (event) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const update = (key, value) => { setDirty(true); setValues((current) => ({ ...current, [key]: value })) }
  const setRound = (index, key, value) => update('rounds', values.rounds.map((round, at) => at === index ? { ...round, [key]: value } : round))
  const addRound = () => update('rounds', [...values.rounds, emptyRound()])
  const askCancel = () => { if (!dirty || window.confirm('Discard your unsaved hackathon changes?')) onCancel() }
  const date = (value) => value ? new Date(value) : null
  const validateStep = (target) => {
    if (target === 0) {
      if (!values.title.trim()) return 'Enter a hackathon title.'
      if (!values.description.trim()) return 'Add a short description for students.'
      if (!['single', 'multiple'].includes(values.domain_selection_mode)) return 'Choose a domain configuration.'
      if (values.domain_selection_mode === 'single' && (values.domains.length !== 1 || !values.domains[0]?.trim())) return 'Enter exactly one fixed domain.'
      if (values.domain_selection_mode === 'multiple' && (values.domains.length < 2 || values.domains.some((name) => !name.trim()))) return 'Enter at least two complete domains for student selection.'
      if (new Set(values.domains.map((name) => name.trim().toLocaleLowerCase())).size !== values.domains.length) return 'Remove duplicate domain names.'
      if (!values.starts_at || !values.ends_at) return 'Choose the hackathon start and end date and time.'
      if (date(values.ends_at) <= date(values.starts_at)) return 'The hackathon end must be later than its start.'
      if (values.registration_opens_at && values.registration_deadline && date(values.registration_deadline) <= date(values.registration_opens_at)) return 'Registration must close after it opens.'
      if (values.registration_opens_at && date(values.registration_opens_at) >= date(values.starts_at)) return 'Registration must open before the hackathon starts.'
      if (values.registration_deadline && date(values.registration_deadline) > date(values.starts_at)) return 'Registration must close before the hackathon starts.'
      if (values.problem_statement_reveal_at && (date(values.problem_statement_reveal_at) < date(values.starts_at) || date(values.problem_statement_reveal_at) > date(values.ends_at))) return 'The problem statement reveal time must fall during the hackathon.'
    }
    if (target === 1 && values.allow_teams) {
      if (!Number.isInteger(Number(values.min_team_size)) || !Number.isInteger(Number(values.max_team_size))) return 'Enter whole numbers for the team size.'
      if (Number(values.min_team_size) < 1 || Number(values.max_team_size) < Number(values.min_team_size)) return 'Team size must be at least 1, and maximum size must be at least minimum size.'
    }
    if (target === 1 && !values.allow_teams && !values.allow_solo) return 'Enable solo or team participation.'
    if (target === 1 && values.registration_fee_enabled &&
      (!/^\d+(\.\d{1,2})?$/.test(String(values.registration_fee_per_person)) || Number(values.registration_fee_per_person) <= 0)) {
      return 'Enter a registration fee greater than ₹0 with no more than two decimal places.'
    }
    if (target === 1 && values.registration_fee_enabled && values.allow_solo && values.allow_teams && String(values.solo_registration_fee ?? '') !== '' &&
      (!/^\d+(\.\d{1,2})?$/.test(String(values.solo_registration_fee)) || Number(values.solo_registration_fee) <= 0)) {
      return 'Enter a solo fee greater than ₹0 with no more than two decimal places, or leave it blank.'
    }
    if (target === 4) {
      let previousEnd = null
      for (let index = 0; index < values.rounds.length; index += 1) {
        const round = values.rounds[index]
        if (!round.name.trim() || !round.starts_at || !round.ends_at || !round.submission_deadline) return `Complete the name, schedule, and deadline for Round ${index + 1}.`
        const start = date(round.starts_at); const end = date(round.ends_at); const deadline = date(round.submission_deadline)
        if (end <= start) return `Round ${index + 1}: end time must be later than its start.`
        if (deadline < start || deadline > end) return `Round ${index + 1}: deadline must fall between the round start and end.`
        if (previousEnd && start < previousEnd) return `Round ${index + 1} must start after the previous round ends.`
        if (start < date(values.starts_at) || end > date(values.ends_at)) return `Round ${index + 1} must fall within the hackathon schedule.`
        if (!Number.isInteger(Number(round.max_upload_mb)) || Number(round.max_upload_mb) < 1 || Number(round.max_upload_mb) > 10) return `Round ${index + 1}: file size must be from 1 to 10 MB.`
        for (let fieldIndex = 0; fieldIndex < (round.submission_fields || []).length; fieldIndex += 1) {
          const field = round.submission_fields[fieldIndex]
          if (!field.label.trim()) return `Round ${index + 1}, field ${fieldIndex + 1}: enter a field label.`
          if (field.type === 'file' && !field.allowed_file_types?.length) return `Round ${index + 1}, ${field.label}: select at least one accepted file type.`
          if (field.type === 'file' && (!Number.isInteger(Number(field.max_files || 1)) || Number(field.max_files || 1) < 1 || Number(field.max_files || 1) > 10)) return `Round ${index + 1}, ${field.label}: maximum files must be from 1 to 10.`
        }
        const criteria = round.evaluation_criteria.filter((entry) => entry.name.trim())
        if (criteria.length !== round.evaluation_criteria.length || criteria.some((entry) => !Number.isInteger(Number(entry.max_score)) || Number(entry.max_score) < 1 || Number(entry.max_score) > 100)) return `Round ${index + 1}: each evaluation criterion needs a name and points from 1 to 100.`
        if (criteria.reduce((sum, entry) => sum + Number(entry.max_score), 0) > 500) return `Round ${index + 1}: combined evaluation points cannot exceed 500.`
        previousEnd = end
      }
    }
    return ''
  }
  const [formError, setFormError] = useState('')
  const goTo = (next) => {
    const validation = validateStep(step)
    if (validation && next > step) { setFormError(validation); return }
    setFormError(''); setStep(next)
  }
  const addDomain = () => {
    const name = domainDraft.trim()
    if (!name) { setFormError('Enter a domain name before adding it.'); return }
    if (values.domains.some((domain) => domain.trim().toLocaleLowerCase() === name.toLocaleLowerCase())) { setFormError('That domain has already been added.'); return }
    setFormError(''); setDirty(true); setValues((current) => ({ ...current, domains: [...current.domains, name] })); setDomainDraft('')
  }
  const removeDomain = (index) => {
    const domain = item?.domains?.find((entry) => entry.name.toLocaleLowerCase() === values.domains[index]?.toLocaleLowerCase())
    if (domain?.registration_count > 0 && !window.confirm(`${domain.name} is already selected by registered students. It will be removed from new registrations, while existing registrations keep their saved selection. Continue?`)) return
    update('domains', values.domains.filter((_, at) => at !== index)); setFormError('')
  }
  const changeDomainMode = (mode) => {
    let domains = values.domains
    if (mode === 'single' && domains.length > 1) {
      if (!window.confirm('Single Fixed Domain offers only the first listed domain to new participants. Other domains will be removed from the available list; existing registrations will keep their saved domains. Continue?')) return
      domains = domains.slice(0, 1)
    }
    setDirty(true); setValues((current) => ({ ...current, domain_selection_mode: mode, domains })); setFormError('')
  }
  const save = (publish) => {
    setFormError('')
    const validation = validateStep(0) || validateStep(1) || validateStep(3) || validateStep(4)
    if (validation) { setFormError(validation); return }
    if (publish && !values.problem_statement_reveal_at) { setFormError('Choose a problem statement reveal date and time before publishing.'); return }
    if (publish && !values.is_published && !window.confirm('Publish this hackathon for students now?')) return
    if (!item?.results_published && values.results_published && !window.confirm('Publish evaluated results now? Students will be able to see the scores and rankings.')) return
    const asIso = (value) => value ? new Date(value).toISOString() : null
    onSave({
      ...values,
      domains: values.domains.map((domain) => domain.trim()),
      starts_at: asIso(values.starts_at), ends_at: asIso(values.ends_at),
      problem_statement_reveal_at: asIso(values.problem_statement_reveal_at),
      registration_opens_at: asIso(values.registration_opens_at), registration_deadline: asIso(values.registration_deadline),
      min_team_size: values.allow_teams ? Number(values.min_team_size) : 1,
      max_team_size: values.allow_teams ? Number(values.max_team_size) : 1,
      registration_limit: values.registration_limit === '' ? null : Number(values.registration_limit),
      registration_fee_enabled: Boolean(values.registration_fee_enabled),
      registration_fee_per_person: values.registration_fee_enabled ? String(values.registration_fee_per_person) : '0.00',
      solo_registration_fee: values.registration_fee_enabled && values.allow_solo && values.allow_teams && String(values.solo_registration_fee ?? '') !== '' ? String(values.solo_registration_fee) : null,
      is_published: Boolean(publish),
      problem_statements: values.problem_statements.map((problem) => problem.text.trim()).filter(Boolean),
      rounds: values.rounds.map((round) => ({
        ...round, starts_at: asIso(round.starts_at), ends_at: asIso(round.ends_at),
        submission_deadline: asIso(round.submission_deadline), max_upload_mb: Number(round.max_upload_mb),
        allowed_file_types: round.submission_fields?.some((field) => field.type === 'file') ? [...new Set(round.submission_fields.filter((field) => field.type === 'file').flatMap((field) => field.allowed_file_types || []))] : round.allowed_file_types,
        submission_fields: round.submission_fields || [], evaluation_criteria: round.evaluation_criteria.map((criterion) => ({ ...criterion, max_score: Number(criterion.max_score) })),
      })),
      banner,
    })
  }
  const currentStatus = item?.is_published ? (new Date(item.ends_at) < new Date() ? 'Completed' : 'Published') : 'Draft'
  const renderStep = () => {
    if (step === 0) return <div className="hackathon-builder-grid">
      <label>Hackathon title<input required maxLength={180} value={values.title} onChange={(event) => update('title', event.target.value)} /></label>
      <label>Hackathon theme<input value={values.theme} onChange={(event) => update('theme', event.target.value)} placeholder="e.g. Climate technology" /></label>
      <fieldset className="hackathon-domain-mode hackathon-builder-wide"><legend>Domain Configuration</legend><label><input type="radio" name="domain-selection-mode" value="single" checked={values.domain_selection_mode === 'single'} onChange={() => changeDomainMode('single')} /><span><strong>Single Fixed Domain</strong><small>Everyone works on the same domain. Students cannot change it.</small></span></label><label><input type="radio" name="domain-selection-mode" value="multiple" checked={values.domain_selection_mode === 'multiple'} onChange={() => changeDomainMode('multiple')} /><span><strong>Multiple Domains — Students Choose One</strong><small>Students select exactly one domain from your list.</small></span></label></fieldset>
      <section className="hackathon-domain-config hackathon-builder-wide"><div><strong>{values.domain_selection_mode === 'single' ? 'Fixed Domain' : 'Available Domains'}</strong><p>{values.domain_selection_mode === 'single' ? 'All participants will be registered in this domain.' : 'Add at least two domains. Each student or team chooses one.'}</p></div>{values.domain_selection_mode === 'single' ? <>{values.domains.length > 1 && <><p className="portal-alert portal-alert-error">This saved configuration has multiple domains from the previous selection behavior. Keep all of them by switching to multiple domains, or explicitly convert to one fixed domain.</p><button type="button" className="portal-secondary-button" onClick={() => { if (window.confirm('Keep only the first domain for new registrations? Existing student selections will remain saved.')) update('domains', values.domains.slice(0, 1)) }}>Use first domain as fixed</button></>}<input required disabled={values.domains.length > 1} value={values.domains[0] || ''} maxLength={120} onChange={(event) => update('domains', [event.target.value])} placeholder="e.g. Artificial Intelligence" aria-label="Fixed hackathon domain" /></> : <><div className="hackathon-domain-add"><input value={domainDraft} maxLength={120} onChange={(event) => setDomainDraft(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); addDomain() } }} placeholder="Add a custom domain" aria-label="New domain name" /><button type="button" className="portal-secondary-button" onClick={addDomain}>+ Add domain</button></div><div className="hackathon-domain-chips">{values.domains.map((domain, index) => <span className="hackathon-domain-chip" key={`${domain}-${index}`}>{domain}<button type="button" title="Remove domain" onClick={() => removeDomain(index)} aria-label={`Remove ${domain}`}>×</button></span>)}{!values.domains.length && <span className="hackathon-helper">No domains added yet.</span>}</div></>}</section>
      <label className="hackathon-builder-wide">Short description<input required maxLength={240} value={values.short_description} onChange={(event) => update('short_description', event.target.value)} placeholder="A one sentence overview for event cards." /></label>
      <label className="hackathon-builder-wide">Detailed description<textarea required rows={4} value={values.description} onChange={(event) => update('description', event.target.value)} placeholder="Full event overview and learning goals." /></label>
      <label>Venue or online mode<input value={values.venue_or_mode} onChange={(event) => update('venue_or_mode', event.target.value)} placeholder="Online, campus venue, or hybrid details" /></label>
      <label>Banner image <span className="hackathon-helper">16:9 landscape (e.g. 1600 × 900) · PNG, JPG, or WebP · up to 5 MB</span><input type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => { const file = event.target.files?.[0] || null; if (file && file.size > 5 * 1024 * 1024) { setFormError('Banner images must be 5 MB or smaller.'); event.target.value = ''; return } setFormError(''); setBanner(file); setDirty(true) }} key={bannerInputKey} /></label>
      {(bannerPreview || item?.banner_download) && <figure className="hackathon-builder-banner-figure">
        <img className="hackathon-builder-banner" src={bannerPreview || item.banner_download} alt={bannerPreview ? 'New banner preview' : `${item.title} current banner`} />
        <figcaption>
          {bannerPreview ? <><strong>New banner</strong><span>Replaces the current one when you save.</span></> : <><strong>Current banner</strong><span>Kept as it is until you choose a new image.</span></>}
          {bannerPreview && item?.banner_download && <button type="button" className="portal-small-button" onClick={() => { setBanner(null); setBannerInputKey((key) => key + 1) }}>Keep current banner</button>}
        </figcaption>
      </figure>}
      <label>Registration opens<input type="datetime-local" value={values.registration_opens_at} onChange={(event) => update('registration_opens_at', event.target.value)} /></label>
      <label>Registration closes<input type="datetime-local" value={values.registration_deadline} onChange={(event) => update('registration_deadline', event.target.value)} /></label>
      <label>Hackathon starts<input required type="datetime-local" value={values.starts_at} onChange={(event) => update('starts_at', event.target.value)} /></label>
      <label>Hackathon ends<input required type="datetime-local" value={values.ends_at} onChange={(event) => update('ends_at', event.target.value)} /></label>
      <label className="hackathon-builder-wide">Problem statement reveal date & time <span className="hackathon-helper">Students will see a countdown until the problem statements are unlocked.</span><input type="datetime-local" value={values.problem_statement_reveal_at} onChange={(event) => update('problem_statement_reveal_at', event.target.value)} /></label>
    </div>
    if (step === 1) return <div className="hackathon-builder-options">
      <fieldset className="hackathon-participation-mode"><legend>Participation mode</legend>
        {[['solo', 'Solo only', 'Every student registers individually.', true, false], ['team', 'Team only', 'Students create a team or join one by invitation.', false, true], ['both', 'Solo or team', 'Each student chooses how to take part.', true, true]].map(([key, title, text, solo, team]) => (
          <label key={key} className={`hackathon-builder-toggle${values.allow_solo === solo && values.allow_teams === team ? ' is-selected' : ''}`}><input type="radio" name="participation-mode" checked={values.allow_solo === solo && values.allow_teams === team} onChange={() => { setDirty(true); setValues((current) => ({ ...current, allow_solo: solo, allow_teams: team })) }} /><span><strong>{title}</strong><small>{text}</small></span></label>
        ))}
      </fieldset>
      {values.allow_teams && <div className="hackathon-builder-grid"><label>Minimum team size<input type="number" min="2" max="100" value={values.min_team_size} onChange={(event) => update('min_team_size', event.target.value)} /></label><label>Maximum team size<input type="number" min="2" max="100" value={values.max_team_size} onChange={(event) => update('max_team_size', event.target.value)} /></label><label>Team registration limit <span className="hackathon-helper">Leave blank for no limit</span><input type="number" min="1" value={values.registration_limit} onChange={(event) => update('registration_limit', event.target.value)} /></label></div>}
      <section className="hackathon-registration-fee-settings"><span className="portal-kicker">REGISTRATION FEE &amp; PAYMENT SETTINGS</span><label className="hackathon-builder-toggle"><input type="checkbox" checked={values.registration_fee_enabled} onChange={(event) => update('registration_fee_enabled', event.target.checked)} /><span><strong>Enable registration fee</strong><small>Students pay securely through Razorpay before their registration is confirmed.</small></span></label>{values.registration_fee_enabled && <label className="hackathon-registration-fee-input">Registration fee per person (₹)<input type="number" min="0.01" step="0.01" required value={values.registration_fee_per_person} onChange={(event) => update('registration_fee_per_person', event.target.value)} placeholder="e.g. 100.00" /><small>{values.allow_teams ? 'A team pays this amount for each confirmed member (invited people who have not registered are not charged).' : 'Each participant pays this amount.'}</small></label>}{values.registration_fee_enabled && values.allow_solo && values.allow_teams && <label className="hackathon-registration-fee-input">Solo participant fee (₹) <span className="hackathon-helper">Optional</span><input type="number" min="0.01" step="0.01" value={values.solo_registration_fee ?? ''} onChange={(event) => update('solo_registration_fee', event.target.value)} placeholder={values.registration_fee_per_person ? `Same as per person (₹${values.registration_fee_per_person})` : 'Same as per person'} /><small>Leave blank to charge solo participants the per-person fee.</small></label>}</section>
      <label className="hackathon-builder-toggle"><input type="checkbox" checked={values.allow_team_changes_after_deadline} onChange={(event) => update('allow_team_changes_after_deadline', event.target.checked)} /><span><strong>Allow team changes after registration closes</strong><small>Students can join teams after the registration deadline.</small></span></label>
      <label>Eligibility criteria<textarea rows={3} value={values.eligibility} onChange={(event) => update('eligibility', event.target.value)} placeholder="Who can participate?" /></label>
    </div>
    if (step === 2) return <div className="hackathon-builder-grid"><label className="hackathon-builder-wide">Participant requirements and resources<textarea rows={4} value={values.participant_requirements} onChange={(event) => update('participant_requirements', event.target.value)} placeholder="Software, equipment, accounts, or other requirements participants should prepare." /></label><label className="hackathon-builder-wide">Prize details<textarea rows={4} value={values.prize_details} onChange={(event) => update('prize_details', event.target.value)} /></label><label className="hackathon-builder-wide">Rules and guidelines<textarea rows={5} value={values.rules} onChange={(event) => update('rules', event.target.value)} /></label></div>
    if (step === 3) return <div className="hackathon-problem-management-note"><Sparkles size={20} /><div><strong>Problem statements are managed separately</strong><p>Create the hackathon first, then open its Problem Statements workspace to add, edit, and publish domain-specific challenge briefs. Published statements stay hidden until the reveal time.</p></div></div>
    if (step === 4) return <div className="hackathon-builder-stack">{values.rounds.map((round, index) => <details className="hackathon-round-builder-card" key={index} open><summary><span><b>Round {index + 1}</b>{round.name || 'Untitled round'}</span><span className="hackathon-round-summary-actions"><button type="button" className="portal-small-button" onClick={(event) => { event.preventDefault(); event.stopPropagation(); update('rounds', [...values.rounds.slice(0, index + 1), { ...round, evaluation_criteria: round.evaluation_criteria.map((criterion) => ({ ...criterion })) }, ...values.rounds.slice(index + 1)]) }}>Duplicate</button><button type="button" className="portal-small-button" onClick={(event) => { event.preventDefault(); event.stopPropagation(); update('rounds', values.rounds.filter((_, at) => at !== index)) }}>Remove</button></span></summary><div className="hackathon-round-builder-content"><label className="hackathon-builder-wide">Round name<input required value={round.name} onChange={(event) => setRound(index, 'name', event.target.value)} placeholder={`Round ${index + 1} name`} /></label><label>Start date and time<input required type="datetime-local" value={round.starts_at} onChange={(event) => setRound(index, 'starts_at', event.target.value)} /></label><label>End date and time<input required type="datetime-local" value={round.ends_at} onChange={(event) => setRound(index, 'ends_at', event.target.value)} /></label><label>Submission deadline<input required type="datetime-local" value={round.submission_deadline} onChange={(event) => setRound(index, 'submission_deadline', event.target.value)} /></label><label>Maximum file size (MB)<input type="number" min="1" max="10" value={round.max_upload_mb} onChange={(event) => setRound(index, 'max_upload_mb', event.target.value)} /></label><label className="hackathon-builder-wide">Round description<textarea rows={3} value={round.description} onChange={(event) => setRound(index, 'description', event.target.value)} /></label><label className="hackathon-builder-wide">Instructions for participants<textarea rows={3} value={round.submission_instructions} onChange={(event) => setRound(index, 'submission_instructions', event.target.value)} /></label><div className="hackathon-builder-wide hackathon-submission-fields"><div className="hackathon-builder-card-head"><strong>Student submission fields</strong><button type="button" className="portal-small-button" onClick={() => setRound(index, 'submission_fields', [...(round.submission_fields || []), { key: `field_${Date.now()}`, label: 'New field', type: 'text', required: true, max_length: 2000 }])}>+ Add field</button></div>{(round.submission_fields || []).length ? <div className="hackathon-submission-field-list">{round.submission_fields.map((field, fieldIndex) => <article className="hackathon-submission-field" key={field.key}><div className="hackathon-submission-field-top"><span>FIELD {String(fieldIndex + 1).padStart(2, '0')}</span><button type="button" className="portal-small-button" onClick={() => setRound(index, 'submission_fields', round.submission_fields.filter((_, at) => at !== fieldIndex))}>Remove field</button></div><div className="hackathon-submission-field-grid"><label>Field label<input required maxLength={100} value={field.label} onChange={(event) => setRound(index, 'submission_fields', round.submission_fields.map((entry, at) => at === fieldIndex ? { ...entry, label: event.target.value } : entry))} /></label><label>Student instructions<input maxLength={500} value={field.instructions || ''} onChange={(event) => setRound(index, 'submission_fields', round.submission_fields.map((entry, at) => at === fieldIndex ? { ...entry, instructions: event.target.value } : entry))} placeholder="Tell students what to provide" /></label><label>Response type<select value={field.type} onChange={(event) => setRound(index, 'submission_fields', round.submission_fields.map((entry, at) => at === fieldIndex ? { ...entry, type: event.target.value, ...(event.target.value === 'file' && !entry.allowed_file_types?.length ? { allowed_file_types: round.allowed_file_types?.length ? [...round.allowed_file_types] : ['.pdf'] } : {}) } : entry))}><option value="text">Text</option><option value="url">URL</option><option value="file">File upload</option></select></label>{field.type === 'file' && <fieldset className="hackathon-file-types hackathon-submission-allowed-types"><legend>Accepted file types</legend>{allowedRoundTypes.map((extension) => <label key={extension}><input type="checkbox" checked={(field.allowed_file_types || []).includes(extension)} onChange={(event) => setRound(index, 'submission_fields', round.submission_fields.map((entry, at) => at === fieldIndex ? { ...entry, allowed_file_types: event.target.checked ? [...(entry.allowed_file_types || []), extension] : (entry.allowed_file_types || []).filter((item) => item !== extension) } : entry))} />{extension.toUpperCase()}</label>)}</fieldset>}{field.type === 'file' && <label>Maximum files<input type="number" min="1" max="10" value={field.max_files || 1} onChange={(event) => setRound(index, 'submission_fields', round.submission_fields.map((entry, at) => at === fieldIndex ? { ...entry, max_files: Number(event.target.value) } : entry))} /></label>}{field.type === 'text' && <label>Maximum characters<input type="number" min="1" max="10000" value={field.max_length || 2000} onChange={(event) => setRound(index, 'submission_fields', round.submission_fields.map((entry, at) => at === fieldIndex ? { ...entry, max_length: Number(event.target.value) } : entry))} /></label>}<label className="hackathon-submission-required"><input type="checkbox" checked={Boolean(field.required)} onChange={(event) => setRound(index, 'submission_fields', round.submission_fields.map((entry, at) => at === fieldIndex ? { ...entry, required: event.target.checked } : entry))} /><span><strong>Required field</strong><small>Students must complete this field.</small></span></label></div></article>)}</div> : <p className="hackathon-submission-fields-empty">No fields configured. Add fields to define what students submit for this round.</p>}</div><div className="hackathon-builder-wide"><div className="hackathon-builder-card-head"><strong>Evaluation criteria</strong><button type="button" className="portal-small-button" onClick={() => setRound(index, 'evaluation_criteria', [...round.evaluation_criteria, { name: '', max_score: 10 }])}>+ Add criterion</button></div>{round.evaluation_criteria.map((criterion, criterionIndex) => <div className="hackathon-criterion-row" key={criterionIndex}><label>Criterion<input value={criterion.name} onChange={(event) => setRound(index, 'evaluation_criteria', round.evaluation_criteria.map((entry, at) => at === criterionIndex ? { ...entry, name: event.target.value } : entry))} /></label><label>Maximum points<input type="number" min="1" value={criterion.max_score} onChange={(event) => setRound(index, 'evaluation_criteria', round.evaluation_criteria.map((entry, at) => at === criterionIndex ? { ...entry, max_score: event.target.value } : entry))} /></label><button type="button" className="portal-small-button" aria-label="Remove criterion" onClick={() => setRound(index, 'evaluation_criteria', round.evaluation_criteria.filter((_, at) => at !== criterionIndex))}>Remove</button></div>)}</div></div></details>)}<button type="button" className="portal-secondary-button hackathon-builder-add" onClick={addRound}>+ Add another round</button></div>
    return <div className="hackathon-review-grid"><article><span className="portal-kicker">EVENT</span><h4>{values.title || 'Untitled hackathon'}</h4><p>{values.short_description || 'No short description entered.'}</p><p>{values.description || 'No detailed description entered.'}</p><span>{formatDate(values.starts_at)} – {formatDate(values.ends_at)}</span><span>{values.venue_or_mode || 'Venue or mode not specified'}</span><button type="button" className="portal-small-button" onClick={() => goTo(0)}>Edit basic information</button></article><article><span className="portal-kicker">PARTICIPATION</span><p>{values.allow_solo ? 'Solo allowed' : 'Solo not allowed'} · {values.allow_teams ? `Teams of ${values.min_team_size}–${values.max_team_size}` : 'Teams disabled'}</p><p>{values.eligibility || 'No eligibility criteria added.'}</p><button type="button" className="portal-small-button" onClick={() => goTo(1)}>Edit participation</button></article><article><span className="portal-kicker">RULES & REWARDS</span><p>{values.participant_requirements || 'No participant requirements added.'}</p><p>{values.prize_details || 'No prize details added.'}</p><p>{values.rules || 'No additional rules added.'}</p><button type="button" className="portal-small-button" onClick={() => goTo(2)}>Edit rules and rewards</button></article><article><span className="portal-kicker">PROBLEM STATEMENTS</span><p>Problem statements are added and published separately after the hackathon is created.</p></article><article><span className="portal-kicker">ROUNDS</span><p>{values.rounds.map((round, index) => `Round ${index + 1}: ${round.name || 'Untitled'} · ${formatDate(round.starts_at)} – ${formatDate(round.ends_at)}`).join('\n') || 'No rounds configured.'}</p><button type="button" className="portal-small-button" onClick={() => goTo(4)}>Edit rounds</button></article><article className="hackathon-review-status"><span className="portal-kicker">CURRENT STATUS</span><strong>{currentStatus}</strong><label className="hackathon-builder-toggle"><input type="checkbox" checked={values.results_published} onChange={(event) => update('results_published', event.target.checked)} /><span><strong>Publish evaluated results</strong><small>Only enable this when results are ready to be shared.</small></span></label></article></div>
  }

  return <form className="portal-editor hackathon-builder" onSubmit={(event) => event.preventDefault()}>
    <div className="portal-editor-heading"><div><span className="portal-kicker">{item ? 'UPDATE HACKATHON' : 'CREATE HACKATHON'}{item && <span className="hackathon-current-status"> · {currentStatus}</span>}</span><h3>{item ? item.title : 'Create a hackathon'}</h3><p>Build the event details, participation settings, problem statements, and rounds.</p></div><button type="button" className="portal-icon-button" onClick={askCancel} aria-label="Close editor"><X size={18} /></button></div>
    <div className="hackathon-builder-progress" aria-label="Form progress">{hackathonSteps.map((label, index) => <button type="button" className={step === index ? 'active' : index < step ? 'done' : ''} key={label} onClick={() => index < step ? goTo(index) : index === step + 1 ? goTo(index) : null}><span>{index + 1}</span>{label}</button>)}</div>
    <section className="hackathon-builder-section"><div className="hackathon-builder-section-heading"><span className="portal-kicker">SECTION {String.fromCharCode(65 + step)}</span><h4>{hackathonSteps[step]}</h4></div>{renderStep()}</section>
    {formError && <p className="portal-error" role="alert">{formError}</p>}
    <div className="portal-editor-actions hackathon-builder-actions"><button type="button" className="portal-secondary-button" onClick={askCancel}>Cancel</button><div>{step > 0 && <button type="button" className="portal-secondary-button" onClick={() => goTo(step - 1)}>Previous</button>}{step < hackathonSteps.length - 1 ? <button type="button" className="portal-primary-button" onClick={() => goTo(step + 1)}>Continue</button> : <><button type="button" className="portal-secondary-button" disabled={busy} onClick={() => save(false)}>{busy ? 'Saving…' : 'Save as draft'}</button><button type="button" className="portal-primary-button" disabled={busy} onClick={() => save(true)}>{busy ? 'Saving…' : item?.is_published ? 'Save changes' : 'Publish for students'}</button></>}</div></div>
  </form>
}

export default function PortalDashboard() {
  const location = useLocation()
  const navigate = useNavigate()
  const reduceMotion = useReducedMotion()
  const pathRole = location.pathname.split('/')[2]
  const [user, setUser] = useState(null)
  const [data, setData] = useState(emptyData)
  const [activeTab, setActiveTab] = useState('overview')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editor, setEditor] = useState(null)
  const [focusCourseId, setFocusCourseId] = useState(null)
  const [bootcampJoinCode, setBootcampJoinCode] = useState('')
  const [search, setSearch] = useState('')
  const [profileDraft, setProfileDraft] = useState(null)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [selectedStudentDetails, setSelectedStudentDetails] = useState(null)
  const [selectedHackathonSubmission, setSelectedHackathonSubmission] = useState(null)
  const [selectedReviewRound, setSelectedReviewRound] = useState(null)
  const [selectedSubmissionTab, setSelectedSubmissionTab] = useState('submission')
  const [evaluationDrafts, setEvaluationDrafts] = useState({})

  const isLead = user?.role === 'lead'
  const navigation = isLead ? leadNavigation : studentNavigation
  const openFromNotification = useCallback((tab) => {
    setActiveTab(navigation.some((item) => item.id === tab) ? tab : 'overview')
    setEditor(null)
    window.scrollTo?.({ top: 0, behavior: 'smooth' })
  }, [navigation])
  const clearCourseFocus = useCallback(() => setFocusCourseId(null), [])
  const [hackathonFocus, setHackathonFocus] = useState(null)
  const openHackathonFromTimer = useCallback((hackathonId) => {
    setHackathonFocus({ id: hackathonId, nonce: Date.now() })
    setActiveTab('hackathons')
    setEditor(null)
    window.scrollTo?.({ top: 0, behavior: 'smooth' })
  }, [])
  useEffect(() => { if (activeTab !== 'hackathons') setHackathonFocus(null) }, [activeTab])
  // Fetches only the bootcamp registrations, so the lead's list can be polled cheaply.
  const refreshBootcampRegistrations = useCallback(async () => {
    const rows = await portalApi('/api/bootcamp-registrations/')
    setData((current) => ({ ...current, bootcampRegistrations: rows }))
  }, [])

  async function loadData(role) {
    const routes = {
      courses: '/api/courses/',
      bootcamps: '/api/bootcamps/',
      hackathons: '/api/hackathons/',
      mentoring: '/api/mentoring-sessions/',
      announcements: '/api/announcements/',
    }
    const entries = await Promise.all(
      Object.entries(routes).map(async ([key, path]) => [key, await portalApi(path)]),
    )
    const next = { ...emptyData, ...Object.fromEntries(entries) }
    if (role === 'student') {
      next.activity = await portalApi('/api/activity/')
      next.certificates = await portalApi('/api/certificates/')
      next.bootcampFeedback = await portalApi('/api/bootcamp-feedback/')
    } else {
      const leadEntries = await Promise.all([
        ['analytics', '/api/analytics/'],
        ['students', '/api/students/'],
        ['certificates', '/api/certificates/'],
        ['enrollments', '/api/enrollments/'],
        ['bootcampRegistrations', '/api/bootcamp-registrations/'],
        ['mentoringRegistrations', '/api/mentoring-registrations/'],
        ['hackathonRegistrations', '/api/hackathon-registrations/'],
        ['hackathonSubmissions', '/api/hackathon-submissions/'],
        ['bootcampFeedback', '/api/bootcamp-feedback/'],
      ].map(async ([key, path]) => [key, await portalApi(path)]))
      Object.assign(next, Object.fromEntries(leadEntries))
    }
    setData(next)
  }

  useEffect(() => {
    let active = true
    async function initialize() {
      try {
        const currentUser = await portalApi('/api/auth/me/')
        if (!active) return
        if (pathRole && ['student', 'lead'].includes(pathRole) && currentUser.role !== pathRole) {
          navigate(`/portal/${currentUser.role}`, { replace: true })
          return
        }
        if (!['student', 'lead'].includes(currentUser.role)) {
          throw new Error('This account does not have a portal role.')
        }
        setUser(currentUser)
        let pendingJoin = ''
        try {
          pendingJoin = sessionStorage.getItem('sltc-bootcamp-join') || ''
          if (pendingJoin && currentUser.role !== 'student') sessionStorage.removeItem('sltc-bootcamp-join')
        } catch { /* storage unavailable */ }
        if (pendingJoin && currentUser.role === 'student') {
          setBootcampJoinCode(pendingJoin)
          setActiveTab('bootcamps')
        }
        // A tapped pop-up notification opens /portal?open=<tab> (see App.jsx).
        let openTab = ''
        try {
          openTab = sessionStorage.getItem('sltc-open-tab') || ''
          sessionStorage.removeItem('sltc-open-tab')
        } catch { /* storage unavailable */ }
        const allowedTabs = (currentUser.role === 'lead' ? leadNavigation : studentNavigation).map((item) => item.id)
        if (openTab && !pendingJoin && allowedTabs.includes(openTab)) setActiveTab(openTab)
        if (!['student', 'lead'].includes(pathRole)) {
          navigate(`/portal/${currentUser.role}`, { replace: true })
        }
        await loadData(currentUser.role)
      } catch (loadError) {
        if (!active) return
        if (loadError.status === 401 || (
          loadError.status === 403 && /authentication credentials were not provided/i.test(loadError.message || '')
        )) {
          navigate('/', { replace: true, state: { requireLogin: true } })
        } else {
          setError(loadError.message || 'The portal could not be loaded.')
        }
      } finally {
        if (active) setLoading(false)
      }
    }
    initialize()
    return () => { active = false }
  }, [navigate, pathRole])

  const mutate = async (path, method, body, successMessage) => {
    setBusy(true)
    setError('')
    setNotice('')
    let createdHackathon = null
    try {
      const bannerFile = body?.banner instanceof File ? body.banner : null
      // The banner travels separately as a file; without a new file the saved banner stays as it is.
      const hasBannerKey = body && typeof body === 'object' && !(body instanceof FormData) && 'banner' in body
      const jsonBody = hasBannerKey ? Object.fromEntries(Object.entries(body).filter(([key]) => key !== 'banner')) : body
      const result = await portalApi(path, {
        method,
        ...(jsonBody === undefined ? {} : { body: JSON.stringify(jsonBody) }),
      })
      if (bannerFile && method === 'POST' && path === '/api/hackathons/') createdHackathon = result
      if (bannerFile) {
        const form = new FormData()
        form.append('banner', bannerFile)
        const bannerPath = path.endsWith('/') ? path : `${path}/`
        const target = method === 'POST' ? `/api/hackathons/${result.id}/` : bannerPath
        await portalApi(target, { method: 'PATCH', body: form })
      }
      if (path === '/api/profile/') {
        setUser(result)
        setProfileDraft(null)
      }
      setNotice(successMessage)
      setEditor(null)
      if (path.startsWith('/api/hackathon-submissions/') && path.endsWith('/review/')) {
        setEvaluationDrafts({})
      }
      if (user) await loadData(user.role)
    } catch (actionError) {
      if (createdHackathon) {
        setEditor({ type: 'hackathons', item: createdHackathon })
        if (user) await loadData(user.role)
        setError(`Hackathon details were saved, but the banner upload failed: ${actionError.message || 'Please choose the image again and save.'}`)
      } else {
        setError(actionError.message || 'The request could not be completed.')
      }
    } finally {
      setBusy(false)
    }
  }

  const logoutUser = async () => {
    setBusy(true)
    try {
      await portalApi('/api/auth/logout/', { method: 'POST' })
      navigate('/', { replace: true })
    } catch (logoutError) {
      setError(logoutError.message || 'Unable to sign out. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  const createOrUpdate = (type, item, payload) => {
    const collection = type === 'mentoring' ? 'mentoring-sessions' : type
    const endpoint = type === 'announcements' ? '/api/announcements/' : `/api/${collection}/`
    const path = item ? `${endpoint}${item.id}/` : endpoint
    mutate(path, item ? 'PATCH' : 'POST', payload, `${resourceLabels[type]} saved.`)
  }

  const removeItem = (type, item) => {
    const collection = type === 'mentoring' ? 'mentoring-sessions' : type
    const endpoint = type === 'announcements' ? '/api/announcements/' : `/api/${collection}/`
    mutate(`${endpoint}${item.id}/`, 'DELETE', undefined, `${resourceLabels[type]} removed.`)
  }

  const currentActivity = data.activity
  const registeredBootcampIds = new Set(currentActivity.bootcamps.map((entry) => entry.bootcamp.id))
  const registeredMentoringIds = new Set(currentActivity.mentoring.map((entry) => entry.session.id))
  const filteredStudents = useMemo(() => data.students.filter((student) => {
    const query = search.trim().toLowerCase()
    return !query || [student.full_name, student.username, student.email]
      .some((value) => value.toLowerCase().includes(query))
  }), [data.students, search])

  const adminControls = (type, item) => (
    <div className="portal-item-actions">
      <button className="portal-small-button" onClick={() => setEditor({ type, item })}>Edit</button>
      <button
        className="portal-small-button"
        onClick={() => mutate(
          `${type === 'mentoring' ? '/api/mentoring-sessions/' : `/api/${type === 'announcements' ? 'announcements' : type}/`}${item.id}/`,
          'PATCH',
          { is_published: !item.is_published },
          item.is_published ? 'Item unpublished.' : 'Item published.',
        )}
      >
        {item.is_published ? 'Unpublish' : 'Publish'}
      </button>
      <button className="portal-small-button portal-danger-button" onClick={() => removeItem(type, item)}>Delete</button>
    </div>
  )

  const renderBootcamps = (management = false) => (
    <>
      {data.bootcamps.length === 0 ? (
        <EmptyState title="No bootcamps yet" detail={management ? 'Publish a bootcamp when its schedule is confirmed.' : 'Upcoming bootcamps will appear here when announced.'} />
      ) : (
        <div className="portal-card-grid">
          {data.bootcamps.map((bootcamp) => {
            const registered = registeredBootcampIds.has(bootcamp.id)
            const closed = bootcamp.registration_deadline && new Date(bootcamp.registration_deadline) < new Date()
            const participants = data.bootcampRegistrations.filter((entry) => entry.bootcamp.id === bootcamp.id).length
            return (
              <PortalCard key={bootcamp.id} eyebrow="HANDS-ON LEARNING" title={bootcamp.title}>
                <p>{bootcamp.description}</p>
                <span className="portal-inline-meta"><CalendarDays size={14} /> {formatDate(bootcamp.starts_at)}</span>
                {isLead
                  ? <>
                      <span className="portal-inline-meta">{participants} registered</span>
                      {data.bootcampRegistrations.filter((entry) => entry.bootcamp.id === bootcamp.id).map((entry) => (
                        <span className="portal-inline-meta" key={entry.id}>{entry.user.full_name}</span>
                      ))}
                    </>
                  : <button
                      className="portal-card-action"
                      disabled={registered || closed || busy}
                      onClick={() => mutate(`/api/bootcamps/${bootcamp.id}/register/`, 'POST', {}, 'You are registered for this bootcamp.')}
                    >{registered ? <><Check size={14} /> Registered</> : closed ? 'Registration closed' : 'Register'}</button>}
                {management && adminControls('bootcamps', bootcamp)}
              </PortalCard>
            )
          })}
        </div>
      )}
    </>
  )

  const renderHackathons = (management = false) => (
    <>
      {data.hackathons.length === 0 ? (
        <EmptyState title="No hackathons yet" detail={management ? 'Add a hackathon once its challenge and rounds are ready.' : 'Hackathons and challenge details will appear here when announced.'} />
      ) : (
        <div className="portal-card-grid portal-hackathon-card-grid">
          {data.hackathons.map((hackathon) => {
            const registration = currentActivity.hackathons.find((entry) => entry.hackathon.id === hackathon.id)
            const registrations = data.hackathonRegistrations.filter((entry) => entry.hackathon.id === hackathon.id)
            const closed = hackathon.registration_deadline && new Date(hackathon.registration_deadline) < new Date()
            const eventState = new Date(hackathon.ends_at) < new Date() ? 'Completed' : new Date(hackathon.starts_at) <= new Date() ? 'Ongoing' : 'Upcoming'
            return (
              <PortalCard key={hackathon.id} className="portal-hackathon-card" eyebrow="COMMUNITY CHALLENGE" title={hackathon.title}>
                <div className="portal-hackathon-poster">
                  {hackathon.banner_download
                    ? <img src={hackathon.banner_download} alt={`${hackathon.title} poster`} loading="lazy" />
                    : <div className="portal-hackathon-poster-placeholder"><span>SLTC HACKATHON</span><strong>{hackathon.theme || hackathon.title}</strong></div>}
                  <StatusBadge status={eventState} />
                </div>
                <p className="portal-hackathon-description">{hackathon.short_description || hackathon.description}</p>
                <div className="portal-hackathon-event-date"><CalendarDays size={17} /><span><small>EVENT DATES</small><strong>{formatDate(hackathon.starts_at)} — {formatDate(hackathon.ends_at)}</strong></span></div>
                {hackathon.registration_deadline && <span className="portal-hackathon-registration-deadline">Registration closes · {formatDate(hackathon.registration_deadline)}</span>}
                {hackathon.domains?.length > 0 && <div className="portal-hackathon-domains"><strong>{hackathon.domain_selection_mode === 'single' ? 'HACKATHON DOMAIN' : 'AVAILABLE DOMAINS'}</strong><div>{hackathon.domains.map((domain) => <span key={domain.id}>{domain.name}</span>)}</div></div>}
                {hackathon.rounds?.length > 0 && <span className="portal-hackathon-round-count">{hackathon.rounds.length} competition rounds</span>}
                {isLead ? (
                  <div className="portal-hackathon-stats"><span><strong>{registrations.length}</strong><small>Registrations</small></span><span><strong>{hackathon.rounds?.length || 0}</strong><small>Rounds</small></span></div>
                ) : registration ? (
                  <HackathonSubmission
                    registration={registration}
                    hackathon={hackathon}
                    showResults={hackathon.results_published}
                    busy={busy}
                    onSubmit={(payload) => mutate(`/api/hackathons/${hackathon.id}/submissions/`, 'POST', payload, 'Your hackathon round submission was saved.')}
                  />
                ) : (
                  <HackathonRegister
                    disabled={busy || Boolean(closed)}
                    closed={Boolean(closed)}
                    onRegister={(teamName) => mutate(`/api/hackathons/${hackathon.id}/register/`, 'POST', { team_name: teamName }, 'Your team is registered.')}
                  />
                )}
                {management && adminControls('hackathons', hackathon)}
              </PortalCard>
            )
          })}
        </div>
      )}
    </>
  )

  const renderMentoring = (management = false) => (
    <>
      {data.mentoring.length === 0 ? (
        <EmptyState title="No sessions scheduled" detail={management ? 'Add mentoring and training sessions when details are confirmed.' : 'New mentoring and training opportunities will be shared here.'} />
      ) : (
        <div className="portal-card-grid">
          {data.mentoring.map((session) => {
            const registered = registeredMentoringIds.has(session.id)
            const participants = data.mentoringRegistrations.filter((entry) => entry.session.id === session.id).length
            return (
              <PortalCard key={session.id} eyebrow="MENTORING & TRAINING" title={session.title}>
                <p>{session.description}</p>
                <span className="portal-inline-meta"><CalendarDays size={14} /> {formatDate(session.starts_at)}</span>
                {session.location && <span className="portal-inline-meta">{session.location}</span>}
                {isLead
                  ? <>
                      <span className="portal-inline-meta">{participants} registered</span>
                      {data.mentoringRegistrations.filter((entry) => entry.session.id === session.id).map((entry) => (
                        <span className="portal-inline-meta" key={entry.id}>{entry.user.full_name}</span>
                      ))}
                    </>
                  : <button
                      className="portal-card-action"
                      disabled={registered || busy}
                      onClick={() => mutate(`/api/mentoring-sessions/${session.id}/register/`, 'POST', {}, 'You are registered for this session.')}
                    >{registered ? <><Check size={14} /> Registered</> : 'Join session'}</button>}
                {management && adminControls('mentoring', session)}
              </PortalCard>
            )
          })}
        </div>
      )}
    </>
  )

  const renderAnnouncements = (management = false) => (
    <>
      {data.announcements.length === 0 ? (
        <EmptyState title="No announcements" detail={management ? 'Important updates you publish will appear here.' : 'There are no new community announcements.'} />
      ) : (
        <div className="portal-announcement-list">
          {data.announcements.map((announcement) => (
            <article key={announcement.id} className="portal-announcement">
              <span className="portal-kicker">{formatDate(announcement.created_at)}</span>
              <h3>{announcement.title}</h3>
              <p>{announcement.body}</p>
              {management && adminControls('announcements', announcement)}
            </article>
          ))}
        </div>
      )}
    </>
  )

  const renderOverview = () => {
    if (isLead) {
      const metrics = [
        ['Registered students', data.analytics.students || 0, UsersRound],
        ['Course enrollments', data.analytics.courses || 0, BookOpen],
        ['Bootcamp registrations', data.analytics.bootcamp_registrations || 0, GraduationCap],
        ['Hackathons', data.analytics.hackathons_total || 0, Sparkles],
        ['Active hackathons', data.analytics.hackathons_active || 0, CalendarDays],
        ['Upcoming hackathons', data.analytics.hackathons_upcoming || 0, CalendarDays],
        ['Hackathon teams', data.analytics.hackathon_teams || 0, UsersRound],
        ['Pending reviews', data.analytics.pending_hackathon_reviews || 0, ClipboardList],
      ]
      const recentRegistrations = [
        ...data.hackathonRegistrations.map((entry) => ({
          id: `hack-${entry.id}`,
          user: entry.user,
          title: `${entry.hackathon.title} · ${entry.team_name}`,
          date: entry.registered_at,
        })),
        ...data.bootcampRegistrations.map((entry) => ({
          id: `bootcamp-${entry.id}`,
          user: entry.user,
          title: entry.bootcamp.title,
          date: entry.created_at,
        })),
        ...data.mentoringRegistrations.map((entry) => ({
          id: `mentoring-${entry.id}`,
          user: entry.user,
          title: entry.session.title,
          date: entry.created_at,
        })),
      ].sort((a, b) => new Date(b.date) - new Date(a.date)).slice(0, 4)
      const upcoming = [...data.bootcamps, ...data.hackathons, ...data.mentoring]
        .filter((entry) => entry.starts_at && new Date(entry.starts_at) >= new Date())
        .sort((a, b) => new Date(a.starts_at) - new Date(b.starts_at))
        .slice(0, 3)
      return (
        <>
          <div className="portal-metric-grid">
            {metrics.map(([label, value, Icon]) => (
              <motion.article key={label} className="portal-metric-card" whileHover={reduceMotion ? undefined : { y: -3 }}>
                <span className="portal-metric-icon"><Icon size={18} /></span>
                <strong>{value}</strong>
                <span>{label}</span>
              </motion.article>
            ))}
          </div>
          <div className="portal-overview-grid">
            <section className="portal-panel">
              <div className="portal-panel-heading"><h3>Upcoming activities</h3><button onClick={() => setActiveTab('bootcamps')}>Manage <ArrowUpRight size={14} /></button></div>
              {upcoming.length ? upcoming.map((entry) => (
                <div className="portal-feed-row" key={`${entry.title}-${entry.starts_at}`}>
                  <span className="portal-feed-icon"><CalendarDays size={16} /></span>
                  <div><strong>{entry.title}</strong><small>{formatDate(entry.starts_at)}</small></div>
                </div>
              )) : <EmptyState title="No upcoming activities" detail="Published activities scheduled for the future will appear here." />}
            </section>
            <section className="portal-panel">
              <div className="portal-panel-heading"><h3>Recent registrations</h3><button onClick={() => setActiveTab('students')}>Students <ArrowUpRight size={14} /></button></div>
              {recentRegistrations.length ? recentRegistrations.map((registration) => (
                <div className="portal-feed-row" key={registration.id}>
                  <span className="portal-avatar-small">{registration.user.full_name.slice(0, 1)}</span>
                  <div><strong>{registration.user.full_name}</strong><small>{registration.title}</small></div>
                </div>
              )) : <EmptyState title="No registrations yet" detail="Student registrations will be listed here." />}
            </section>
          </div>
          <section className="portal-panel portal-announcements-panel">
            <div className="portal-panel-heading"><h3>Community announcements</h3><button onClick={() => setActiveTab('announcements')}>View all <ArrowUpRight size={14} /></button></div>
            {renderAnnouncements()}
          </section>
        </>
      )
    }

    const counts = summarizeActivity(currentActivity)
    const upcoming = [...data.bootcamps, ...data.hackathons, ...data.mentoring]
      .filter((entry) => entry.starts_at && new Date(entry.starts_at) >= new Date())
      .sort((a, b) => new Date(a.starts_at) - new Date(b.starts_at))
      .slice(0, 3)
    return (
      <>
        <div className="portal-metric-grid">
          {counts.map(({ key, label, value, icon: Icon }) => (
          <motion.article key={key} className="portal-metric-card" whileHover={reduceMotion ? undefined : { y: -3 }}>
              <span className="portal-metric-icon"><Icon size={18} /></span>
              <strong>{value}</strong>
              <span>{label} joined</span>
            </motion.article>
          ))}
        </div>
        <div className="portal-overview-grid">
          <section className="portal-panel">
            <div className="portal-panel-heading"><h3>Upcoming activities</h3><button onClick={() => setActiveTab('bootcamps')}>Explore <ArrowUpRight size={14} /></button></div>
            {upcoming.length ? upcoming.map((entry) => (
              <div className="portal-feed-row" key={`${entry.title}-${entry.starts_at}`}>
                <span className="portal-feed-icon"><CalendarDays size={16} /></span>
                <div><strong>{entry.title}</strong><small>{formatDate(entry.starts_at)}</small></div>
              </div>
            )) : <EmptyState title="Nothing scheduled yet" detail="New community activities will appear as soon as they are announced." />}
          </section>
          <section className="portal-panel">
            <div className="portal-panel-heading"><h3>Your learning</h3><button onClick={() => setActiveTab('activity')}>My activity <ArrowUpRight size={14} /></button></div>
            {currentActivity.courses.length ? currentActivity.courses.slice(0, 3).map((entry) => (
              <div className="portal-feed-row" key={entry.id}>
                <span className="portal-feed-icon"><BookOpen size={16} /></span>
                <div><strong>{entry.course.title}</strong><small>{entry.status === 'completed' ? 'Completed' : 'In progress'}</small></div>
              </div>
            )) : <EmptyState title="Your learning starts here" detail="Explore published courses and enroll to keep them in your activity." />}
          </section>
        </div>
        <section className="portal-panel portal-announcements-panel">
          <div className="portal-panel-heading"><h3>Community announcements</h3><Bell size={16} /></div>
          {renderAnnouncements()}
        </section>
      </>
    )
  }

  const renderHackathonReview = () => {
    const selected = selectedHackathonSubmission && (data.hackathonSubmissions.find((entry) => entry.id === selectedHackathonSubmission.id) || selectedHackathonSubmission)
    if (selected) {
      const hackathon = selected.registration.hackathon
      const round = hackathon.rounds?.find((item) => item.name === selected.round_name)
      const fields = round?.submission_fields || []
      const values = selected.submission_data || {}
      const roundNumber = Math.max(0, hackathon.rounds?.findIndex((item) => item.name === selected.round_name) ?? -1) + 1
      const teamLead = selected.registration.team?.leader || selected.registration.user
      const answers = fields.flatMap((field) => {
        if (field.type === 'file') {
          const files = (selected.files || []).filter((file) => file.field_key === field.key)
          return files.length ? [{ key: field.key, label: field.label, files }] : []
        }
        const value = values[field.key] || (field.key === 'project_description' ? selected.project_description : field.key === 'project_link' ? selected.submission_url : field.key === 'submission_notes' ? selected.submission_notes : '')
        return value ? [{ ...field, value }] : []
      })
      const listedFiles = new Set(answers.flatMap((answer) => answer.files || []).map((file) => file.id))
      const extraFiles = (selected.files || []).filter((file) => !listedFiles.has(file.id))
      const scoreDraft = evaluationDrafts[selected.id] || {}
      const scoreBreakdown = normalizeScoreBreakdown(scoreDraft.score_breakdown ?? selected.score_breakdown)
      const currentScoreTotal = scoreDraft.evaluation_score ?? (Object.keys(scoreBreakdown).length ? Object.values(scoreBreakdown).reduce((sum, value) => sum + Number(value || 0), 0) : selected.evaluation_score ?? 0)
      return <section className="lead-submission-detail">
        <button className="lead-submission-back" onClick={() => { setSelectedHackathonSubmission(null); setSelectedSubmissionTab('submission') }}><ArrowLeft size={17} /> Back to Round {selectedReviewRound?.roundNumber || roundNumber} teams</button>
        <header className="lead-submission-detail-heading"><span className="portal-kicker">{hackathon.title} · Round {roundNumber} · {selected.round_name}</span><h2>{selected.registration.team?.name || selected.registration.team_name}</h2><p>Team lead · {teamLead.full_name} · Submitted {formatDate(selected.submitted_at)}{selected.registration.selected_domains?.length ? ` · ${selected.registration.selected_domains.map((domain) => domain.name).join(', ')}` : ''}</p></header>
        <nav className="lead-submission-tabs" aria-label="Submission details"><button className={selectedSubmissionTab === 'submission' ? 'active' : ''} onClick={() => setSelectedSubmissionTab('submission')}>Student submission</button><button className={selectedSubmissionTab === 'evaluation' ? 'active' : ''} onClick={() => setSelectedSubmissionTab('evaluation')}>Evaluation</button></nav>
        {selectedSubmissionTab === 'submission' ? <div className="lead-submission-content">
          {answers.map((answer) => <article className="lead-submission-answer" key={answer.key}><h3>{answer.label}</h3>{answer.files ? <div className="lead-submission-files">{answer.files.map((file) => <a key={file.id} href={file.download_url} target="_blank" rel="noreferrer"><ArrowUpRight size={16} />{file.name}</a>)}</div> : answer.type === 'url' ? <a className="lead-submission-url" href={answer.value} target="_blank" rel="noreferrer">{answer.value}<ArrowUpRight size={16} /></a> : <p>{answer.value}</p>}</article>)}
          {extraFiles.length > 0 && <article className="lead-submission-answer"><h3>Attached files</h3><div className="lead-submission-files">{extraFiles.map((file) => <a key={file.id} href={file.download_url} target="_blank" rel="noreferrer"><ArrowUpRight size={16} />{file.name}</a>)}</div></article>}
          {!answers.length && !extraFiles.length && <p className="lead-submission-empty">No submission details were entered for this round.</p>}
        </div> : <div className="lead-submission-evaluation">
          <div className="lead-submission-status-line"><span>{scoreDraft.evaluation_status ? 'Selected status' : 'Current status'}</span><strong>{(scoreDraft.evaluation_status || selected.evaluation_status).replaceAll('_', ' ')}</strong></div>
          {!!round?.evaluation_criteria?.length && <div className="portal-rubric-grid">{round.evaluation_criteria.map((criterion) => <label key={criterion.name}>{criterion.name} · max {criterion.max_score}<input type="number" min="0" max={criterion.max_score} value={scoreBreakdown[criterion.name] ?? ''} onChange={(event) => { const next = { ...scoreBreakdown }; if (event.target.value === '') delete next[criterion.name]; else next[criterion.name] = Number(event.target.value); setEvaluationDrafts((drafts) => ({ ...drafts, [selected.id]: { ...drafts[selected.id], score_breakdown: next, evaluation_score: Object.values(next).reduce((sum, value) => sum + Number(value || 0), 0) } })) }} /></label>)}<span className="portal-inline-meta">Total: {currentScoreTotal} / {round.evaluation_criteria.reduce((sum, criterion) => sum + criterion.max_score, 0)}</span></div>}
          <label className="portal-review-field">Evaluator feedback<textarea rows={3} value={scoreDraft.evaluation_notes ?? selected.evaluation_notes} onChange={(event) => setEvaluationDrafts((drafts) => ({ ...drafts, [selected.id]: { ...drafts[selected.id], evaluation_notes: event.target.value } }))} /></label>
          <label className="portal-review-field">Status<select value={scoreDraft.evaluation_status || selected.evaluation_status} onChange={(event) => setEvaluationDrafts((drafts) => ({ ...drafts, [selected.id]: { ...drafts[selected.id], evaluation_status: event.target.value } }))}>{['pending', 'under_review', 'reviewed', 'accepted', 'rejected', 'needs_changes', 'resubmission_required'].map((status) => <option key={status} value={status}>{status.replaceAll('_', ' ')}</option>)}</select></label>
          <label className="lead-resubmission-option"><input type="checkbox" checked={Boolean(scoreDraft.is_resubmission_enabled ?? selected.is_resubmission_enabled)} onChange={(event) => setEvaluationDrafts((drafts) => ({ ...drafts, [selected.id]: { ...drafts[selected.id], is_resubmission_enabled: event.target.checked } }))} /><span><strong>Allow resubmission after deadline</strong><small>Let this team update its submission after the deadline.</small></span></label>
          <button className="portal-primary-button" disabled={busy} onClick={() => mutate(`/api/hackathon-submissions/${selected.id}/review/`, 'PATCH', { evaluation_status: scoreDraft.evaluation_status || selected.evaluation_status, evaluation_notes: scoreDraft.evaluation_notes ?? selected.evaluation_notes, evaluation_score: scoreDraft.evaluation_score ?? selected.evaluation_score, score_breakdown: scoreDraft.score_breakdown ?? selected.score_breakdown, is_resubmission_enabled: scoreDraft.is_resubmission_enabled ?? selected.is_resubmission_enabled }, 'Evaluation saved.')}>Save evaluation</button>
        </div>}
      </section>
    }
    const groups = data.hackathons.map((hackathon) => ({
      id: hackathon.id,
      title: hackathon.title,
      rounds: hackathon.rounds || [],
      entries: data.hackathonSubmissions.filter((entry) => entry.registration.hackathon.id === hackathon.id),
    })).sort((a, b) => a.title.localeCompare(b.title))
    if (selectedReviewRound) {
      const group = groups.find((item) => item.id === selectedReviewRound.hackathonId)
      const rounds = group?.rounds.length ? group.rounds : [...new Map((group?.entries || []).map((entry) => [entry.round_name, { name: entry.round_name }])).values()]
      const round = rounds.find((item) => item.name === selectedReviewRound.roundName)
      if (group && round) {
        const entries = group.entries.filter((entry) => entry.round_name === round.name).sort((a, b) => {
          const nameA = a.registration.team?.name || a.registration.team_name
          const nameB = b.registration.team?.name || b.registration.team_name
          return nameA.localeCompare(nameB)
        })
        const scoredCount = group.entries.filter((entry) => entry.evaluation_score !== null && entry.evaluation_score !== undefined).length
        const allScored = group.entries.length > 0 && scoredCount === group.entries.length
        const published = data.hackathons.find((item) => item.id === group.id)?.results_published
        return <section className="lead-review-round-page">
          <button type="button" className="lead-submission-back" onClick={() => setSelectedReviewRound(null)}><ArrowLeft size={17} /> All rounds</button>
          <header className="lead-review-round-page-heading"><span className="portal-kicker">{group.title}</span><div><span className="lead-round-number">Round {selectedReviewRound.roundNumber}</span><h2>{round.name}</h2></div><p>{entries.length} team{entries.length === 1 ? '' : 's'} submitted this round.</p></header>
          <div className="lead-round-review-list">{entries.length ? entries.map((entry) => {
            const teamName = entry.registration.team?.name || entry.registration.team_name
            const teamLead = entry.registration.team?.leader?.full_name || entry.registration.user.full_name
            const evaluated = entry.evaluation_score !== null && entry.evaluation_score !== undefined
            return <button type="button" className="lead-round-team-card" key={entry.id} onClick={() => { setSelectedHackathonSubmission(entry); setSelectedSubmissionTab('submission') }}>
              <span className="lead-round-team-card-top"><strong>{teamName}</strong><StatusBadge status={evaluated ? 'scored' : 'needs_evaluation'} /></span>
              <span className="lead-round-team-lead">Team lead · {teamLead}</span>
              <span className="lead-round-team-time">Submitted {formatDate(entry.submitted_at)}</span>
              <span className="lead-round-entry-open">View submission &amp; evaluate <ArrowUpRight size={15} /></span>
            </button>
          }) : <EmptyState title="No submissions for this round" detail="Teams will appear here after they submit their work." />}</div>
          <div className="lead-round-publish-panel"><div><strong>{published ? 'Results published' : `Scores assigned · ${scoredCount} of ${group.entries.length}`}</strong><span>{published ? 'Students can see published scores and evaluator feedback.' : 'Publish is available after every submitted team across all rounds has a saved score.'}</span></div><button type="button" className="portal-primary-button" disabled={busy || published || !allScored} onClick={() => { if (window.confirm(`Publish all evaluated scores for ${group.title}? Students will be able to see their results.`)) mutate(`/api/hackathons/${group.id}/`, 'PATCH', { results_published: true }, 'All hackathon results published to students.') }}>{published ? 'Published' : 'Publish all results'}</button></div>
        </section>
      }
    }
    return <div className="lead-hackathon-review-list">
      {groups.length === 0 ? <EmptyState title="No submissions yet" detail="Submitted teams will appear under their hackathon and round." /> : groups.map((group) => {
        const rounds = group.rounds.length
          ? group.rounds
          : [...new Map(group.entries.map((entry) => [entry.round_name, { name: entry.round_name }])).values()]
        return <article className="lead-hackathon-review-card" key={group.id}>
          <header className="lead-hackathon-review-heading"><span className="portal-kicker">HACKATHON ROUNDS</span><h3>{group.title}</h3></header>
          <div className="lead-hackathon-review-rounds">{rounds.map((round, index) => {
            const count = group.entries.filter((entry) => entry.round_name === round.name).length
            return <button type="button" className="lead-review-round-tile" key={round.name} onClick={() => setSelectedReviewRound({ hackathonId: group.id, roundName: round.name, roundNumber: index + 1 })}>
              <span className="lead-round-number">Round {index + 1}</span><strong>{round.name}</strong><span>{count} submission{count === 1 ? '' : 's'}</span>{round.submission_deadline && <small>Deadline · {formatDate(round.submission_deadline)}</small>}<span className="lead-review-round-open">Open round <ArrowUpRight size={15} /></span>
            </button>
          })}</div>
        </article>
      })}
    </div>
  }
  const renderStudents = () => (
    <>
      {selectedStudentDetails && (
        <section className="portal-panel portal-student-detail">
          <div className="portal-panel-heading">
            <div>
              <span className="portal-kicker">STUDENT PROFILE</span>
              <h3>{selectedStudentDetails.user.full_name}</h3>
            </div>
            <button className="portal-icon-button" onClick={() => setSelectedStudentDetails(null)} aria-label="Close student details"><X size={15} /></button>
          </div>
          <p className="portal-inline-meta">@{selectedStudentDetails.user.username} · {selectedStudentDetails.user.email}</p>
          {[
            ['Courses', selectedStudentDetails.courses.map((entry) => `${entry.course.title} · ${entry.status}`)],
            ['Bootcamps', selectedStudentDetails.bootcamps.map((entry) => entry.bootcamp.title)],
            ['Hackathons', selectedStudentDetails.hackathons.map((entry) => `${entry.hackathon.title} · ${entry.team_name}`)],
            ['Mentoring & training', selectedStudentDetails.mentoring.map((entry) => entry.session.title)],
          ].map(([label, entries]) => (
            <div className="portal-student-participation" key={label}>
              <strong>{label}</strong>
              <span>{entries.length ? entries.join(' · ') : 'No participation recorded'}</span>
            </div>
          ))}
        </section>
      )}
      <label className="portal-search">
        <Search size={16} />
        <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search name, username, or email" />
      </label>
      {filteredStudents.length === 0 ? (
        <EmptyState title={search ? 'No matching students' : 'No students registered'} detail={search ? 'Try another name, username, or email.' : 'Registered students will appear here.'} />
      ) : (
        <div className="portal-student-list">
          {filteredStudents.map((student) => (
            <article className="portal-student-row" key={student.id}>
              <span className="portal-avatar">{student.full_name.slice(0, 1)}</span>
              <div><strong>{student.full_name}</strong><span>@{student.username} · {student.email}</span></div>
              <button
                className="portal-small-button"
                onClick={async () => {
                  try {
                    const details = await portalApi(`/api/students/${student.id}/`)
                    setSelectedStudentDetails(details)
                  } catch (detailError) {
                    setError(detailError.message)
                  }
                }}
              >Participation</button>
            </article>
          ))}
        </div>
      )}
    </>
  )

  const renderActivity = () => {
    const rows = [
      ...currentActivity.courses.map((entry) => ({ id: `c-${entry.id}`, title: entry.course.title, type: 'Course', detail: entry.status === 'completed' ? 'Completed' : 'In progress', tone: entry.status === 'completed' ? 'completed' : 'registration' })),
      ...currentActivity.bootcamps.map((entry) => ({ id: `b-${entry.id}`, title: entry.bootcamp.title, type: 'Bootcamp', detail: 'Registered' })),
      ...currentActivity.hackathons.map((entry) => ({
        id: `h-${entry.id}`,
        title: entry.hackathon.title,
        type: `Hackathon · ${entry.team_name}`,
        detail: entry.submissions.length
          ? `${entry.submissions.length} submission${entry.submissions.length === 1 ? '' : 's'}${entry.submissions.some((submission) => submission.evaluation_status) ? ` · ${entry.submissions.map((submission) => submission.evaluation_status).filter(Boolean).join(', ')}` : ''}`
          : 'Registered',
      })),
      ...currentActivity.mentoring.map((entry) => ({ id: `m-${entry.id}`, title: entry.session.title, type: 'Mentoring & Training', detail: 'Registered' })),
    ]
    if (!rows.length) return <EmptyState title="Your activity will show up here" detail="Enroll in a course or register for an event to see your progress." />
    return (
      <div className="portal-activity-list">
        {rows.map((entry) => (
          <article className="portal-activity-row" key={entry.id}>
            <span className="portal-feed-icon"><Check size={16} /></span>
            <div><strong>{entry.title}</strong><small>{entry.type}</small></div>
            <StatusBadge tone={entry.tone || (entry.detail === 'Registered' ? 'registration' : 'completed')} label={entry.detail} />
          </article>
        ))}
      </div>
    )
  }

  const saveProfile = () => {
    const changed = profileDraft && Object.entries(profileDraft).some(([key, value]) => (user[key] || '') !== value)
    if (!changed) {
      // Nothing edited: confirm instead of sending an empty update the server would reject.
      setError('')
      setNotice('')
      setTimeout(() => setNotice('Your profile is already up to date.'), 0)
      return undefined
    }
    return mutate('/api/profile/', 'PATCH', profileDraft, 'Profile updated.')
  }

  const renderProfile = () => {
    const draft = profileDraft || {
      full_name: user.full_name,
      username: user.username,
      email: user.email,
      position: user.position || '',
    }
    const update = (key, value) => setProfileDraft((current) => ({
      ...(current || {
        full_name: user.full_name,
        username: user.username,
        email: user.email,
        position: user.position || '',
      }),
      [key]: value,
    }))
    return (
      <form className="portal-profile-form" onSubmit={(event) => { event.preventDefault(); saveProfile() }}>
        <div className="portal-profile-heading">
          <span className="portal-avatar portal-avatar-large">{user.full_name.slice(0, 1)}</span>
          <div><span className="portal-kicker">{isLead ? 'LEAD PROFILE' : 'STUDENT PROFILE'}</span><h3>{user.full_name}</h3><p>{isLead ? 'Update your contact details and team role. Portal access remains managed by SLTC.' : 'Update your account details. Your portal access role is managed by SLTC.'}</p></div>
        </div>
        <label>Full name<input required maxLength={160} value={draft.full_name} onChange={(event) => update('full_name', event.target.value)} /></label>
        <label>Username<input required minLength={3} maxLength={30} pattern="[A-Za-z0-9._\-]+" value={draft.username} onChange={(event) => update('username', event.target.value)} /></label>
        <label>Email address<input required type="email" value={draft.email} onChange={(event) => update('email', event.target.value)} /></label>
        {isLead && <label>Team role / designation<input maxLength={80} value={draft.position} placeholder="e.g. Technical Lead" onChange={(event) => update('position', event.target.value)} /></label>}
        <label>Portal access role<input value={user.role === 'lead' ? 'Lead' : 'Student'} disabled /></label>
        <button className="portal-primary-button" type="submit" disabled={busy}>Save profile</button>
      </form>
    )
  }

  const renderContent = () => {
    if (editor) {
      if (editor.type === 'courses') {
        return (
          <CourseEditor
            key={`courses-${editor.item?.id || 'new'}`}
            item={editor.item}
            user={user}
            onCancel={() => setEditor(null)}
            onSaved={(savedCourse, message) => {
              setEditor(null)
              setError('')
              setNotice(message)
              setFocusCourseId(savedCourse.id)
              loadData(user.role).catch((loadError) => setError(loadError.message || 'Courses could not be refreshed.'))
            }}
          />
        )
      }
      return editor.type === 'hackathons' ? (
        <HackathonBuilder
          key={`hackathons-${editor.item?.id || 'new'}`}
          item={editor.item}
          busy={busy}
          onCancel={() => setEditor(null)}
          onSave={(payload) => createOrUpdate(editor.type, editor.item, payload)}
        />
      ) : (
        <AdminItemForm
          key={`${editor.type}-${editor.item?.id || 'new'}`}
          type={editor.type}
          item={editor.item}
          busy={busy}
          onCancel={() => setEditor(null)}
          onSave={(payload) => createOrUpdate(editor.type, editor.item, payload)}
        />
      )
    }
    switch (activeTab) {
      case 'overview': return renderOverview()
      case 'courses': return (
        <CourseWorkspace
          courses={data.courses}
          isLead={isLead}
          user={user}
          onReload={() => loadData(user.role).catch((loadError) => setError(loadError.message || 'Courses could not be refreshed.'))}
          focusCourseId={focusCourseId}
          onFocusHandled={clearCourseFocus}
        />
      )
      case 'bootcamps': return (
        <BootcampWorkspace
          bootcamps={data.bootcamps}
          registrations={data.bootcampRegistrations}
          activity={data.activity}
          certificates={data.certificates}
          feedback={data.bootcampFeedback}
          students={data.students}
          isLead={isLead}
          user={user}
          onReload={() => loadData(user.role)}
          onRefreshRegistrations={isLead ? refreshBootcampRegistrations : undefined}
          pendingJoinCode={bootcampJoinCode}
          onJoinCodeUsed={() => {
            setBootcampJoinCode('')
            try { sessionStorage.removeItem('sltc-bootcamp-join') } catch { /* storage unavailable */ }
          }}
        />
      )
      case 'hackathons': return isLead ? (
        <>
          <HackathonWorkspace
            hackathons={data.hackathons}
            activity={data.activity.hackathons}
            registrations={data.hackathonRegistrations}
            hackathonSubmissions={data.hackathonSubmissions}
            isLead
            user={user}
            onReload={() => loadData(user.role)}
            onEditHackathon={(hackathon) => setEditor({ type: 'hackathons', item: hackathon })}
          />
        </>
      ) : <HackathonWorkspace
        hackathons={data.hackathons}
        activity={data.activity.hackathons}
        user={user}
        focus={hackathonFocus}
        onReload={() => loadData(user.role)}
      />
      case 'mentoring': return renderMentoring(isLead)
      case 'students': return renderStudents()
      case 'announcements': return renderAnnouncements(isLead)
      case 'certificate-templates': return isLead ? (
        <CertificateTemplates notify={(message, kind) => { if (kind === 'error') { setNotice(''); setError(message) } else { setError(''); setNotice(message) } }} />
      ) : null
      case 'analytics': return (
        <>
          <div className="portal-metric-grid portal-metric-grid-wide">
            {[
              ['Hackathons', data.analytics.hackathons_total || 0, Sparkles],
              ['Active now', data.analytics.hackathons_active || 0, CalendarDays],
              ['Upcoming', data.analytics.hackathons_upcoming || 0, CalendarDays],
              ['Registered participants', data.analytics.hackathon_registrations || 0, UsersRound],
              ['Teams', data.analytics.hackathon_teams || 0, UsersRound],
              ['Submissions', data.analytics.hackathon_submissions || 0, ClipboardList],
              ['Awaiting review', data.analytics.pending_hackathon_reviews || 0, ShieldCheck],
              ['Published result sets', data.analytics.published_hackathon_results || 0, Check],
            ].map(([label, value, Icon]) => (
              <article key={label} className="portal-metric-card"><span className="portal-metric-icon"><Icon size={18} /></span><strong>{value}</strong><span>{label}</span></article>
            ))}
          </div>
          <div className="portal-hackathon-charts">
            <DataBars title="Registrations over time" rows={(data.analytics.registrations_by_month || []).map((item) => ({ label: item.month, value: item.total }))} empty="No hackathon registrations recorded in the last six months." />
            <DataBars title="Participation by domain" rows={(data.analytics.hackathon_participation_by_domain || []).map((item) => ({ label: item.domain, value: item.registrations }))} empty="Add hackathon themes to compare domain participation." />
            <DataBars title="Submission evaluation status" rows={(data.analytics.hackathon_submission_statuses || []).map((item) => ({ label: item.evaluation_status.replaceAll('_', ' '), value: item.total }))} empty="No submissions have been received." />
          </div>
        </>
      )
      case 'activity': return renderActivity()
      case 'certificates': return (
        <CertificateWorkspace
          isLead={isLead}
          students={data.students}
          initialCertificates={data.certificates}
          onReload={() => loadData(user.role)}
        />
      )
      case 'profile': return renderProfile()
      default: return renderOverview()
    }
  }

  const currentPage = navigation.find((item) => item.id === activeTab)?.label || 'Overview'
  const pageIntro = navigation.find((item) => item.id === activeTab)?.intro ?? ''

  if (loading) {
    return <main className="portal-loading"><span className="portal-loader" /><p>Securing your SLTC portal session…</p></main>
  }
  if (!user) {
    return (
      <main className="portal-loading">
        <div className="portal-loading-card">
          <ShieldCheck size={25} />
          <h1>Portal unavailable</h1>
          <p>{error || 'Your portal session could not be verified. Check that the backend is running.'}</p>
          <button className="portal-primary-button" onClick={() => navigate('/')}>Return to SLTC</button>
        </div>
      </main>
    )
  }

  return (
    <div className="portal-shell">
      <AnimatePresence>
        {mobileMenuOpen && <motion.button className="portal-mobile-scrim" aria-label="Close menu" onClick={() => setMobileMenuOpen(false)} initial={reduceMotion ? false : { opacity: 0 }} animate={{ opacity: 1 }} exit={reduceMotion ? undefined : { opacity: 0 }} />}
      </AnimatePresence>
      <aside className={`portal-sidebar ${mobileMenuOpen ? 'portal-sidebar-open' : ''}`}>
        <a href="/" className="portal-brand" aria-label="SLTC home">
          <img src="/assets/sltc-symbol.png" alt="" />
          <span><strong>SLTC</strong><small>MEMBER PORTAL</small></span>
        </a>
        <div className="portal-sidebar-label">{isLead ? 'COMMUNITY MANAGEMENT' : 'YOUR COMMUNITY'}</div>
        <nav className="portal-nav" aria-label="Portal sections">
          {navigation.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={`portal-nav-item ${activeTab === id ? 'portal-nav-active' : ''}`}
              onClick={() => { setActiveTab(id); setEditor(null); setMobileMenuOpen(false) }}
            >
              <Icon size={17} /><span>{label}</span>
              {activeTab === id && <motion.i layoutId="portal-nav-indicator" />}
            </button>
          ))}
        </nav>
        <div className="portal-sidebar-footer">
          <button className="portal-signout" onClick={logoutUser} disabled={busy}><DoorOpen size={16} /> Sign out</button>
        </div>
      </aside>

      <main className="portal-main">
        <header className="portal-header">
          <button className="portal-menu-button" onClick={() => setMobileMenuOpen(true)} aria-label="Open menu"><Menu size={20} /></button>
          <div className="portal-breadcrumb"><span>SLTC Portal</span><ChevronDown size={13} /><strong>{currentPage}</strong></div>
          <div className="portal-header-actions">
            <NotificationBell onOpenTab={openFromNotification} />
            <div className="portal-user-chip">
              <span className="portal-avatar">{user.full_name.slice(0, 1)}</span>
              <span><strong>{user.full_name}</strong><small>{isLead ? user.position || 'Community Lead' : 'Student'}</small></span>
            </div>
            <button className="portal-icon-button portal-header-signout" onClick={logoutUser} disabled={busy} aria-label="Sign out"><DoorOpen size={17} /></button>
          </div>
        </header>

        <PushToasts onOpenTab={openFromNotification} />
        {!isLead && <HackathonCountdowns hackathons={data.hackathons} registrations={data.activity.hackathons} onOpen={openHackathonFromTimer} />}
        <div className="portal-content">
          <PushPrompt />
          <motion.div
            key={`${activeTab}-${editor?.type || 'content'}`}
            className="portal-page"
            initial={reduceMotion ? false : { opacity: 0, y: 9 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.24 }}
          >
            <div className="portal-page-heading">
              <div>
                <span className="portal-kicker">{isLead ? 'SLTC COMMUNITY' : 'STUDENT SPACE'}</span>
                <h1>{activeTab === 'overview' ? `Welcome, ${user.full_name.split(' ')[0]}.` : currentPage}</h1>
                {pageIntro && <p>{pageIntro}</p>}
              </div>
              {isLead && activeTab !== 'overview' && ['courses', 'hackathons', 'mentoring', 'announcements'].includes(activeTab) && !editor && (
                <button className="portal-primary-button" onClick={() => setEditor({ type: activeTab, item: null })}><Plus size={16} /> Create {resourceLabels[activeTab]?.toLowerCase() || 'item'}</button>
              )}
            </div>
            {(error || notice) && (
              <div className={`portal-alert ${error ? 'portal-alert-error' : 'portal-alert-success'}`} role="status">
                <span>{error || notice}</span>
                <button onClick={() => { setError(''); setNotice('') }} aria-label="Dismiss message"><X size={15} /></button>
              </div>
            )}
            {renderContent()}
          </motion.div>
        </div>
        <footer className="portal-footer"><span>SLTC · Student-Led Tech Community</span><span>By Students. For Students. Together We Grow.</span></footer>
      </main>
    </div>
  )
}

function PortalCard({ eyebrow, title, children, className = '' }) {
  const reduceMotion = useReducedMotion()
  return (
    <motion.article className={`portal-content-card ${className}`.trim()} whileHover={reduceMotion ? undefined : { y: -3 }} transition={{ duration: 0.18 }}>
      <span className="portal-kicker">{eyebrow}</span>
      <h3>{title}</h3>
      {children}
    </motion.article>
  )
}

function HackathonRegister({ disabled, closed, onRegister }) {
  const [teamName, setTeamName] = useState('')
  return (
    <form className="portal-hackathon-register" onSubmit={(event) => { event.preventDefault(); onRegister(teamName) }}>
      <label>
        Team name
        <input required maxLength={120} value={teamName} onChange={(event) => setTeamName(event.target.value)} placeholder="Your team name" />
      </label>
      <button className="portal-card-action" type="submit" disabled={disabled || !teamName.trim()}>
        {closed ? 'Registration closed' : 'Register team'}
      </button>
    </form>
  )
}

function HackathonSubmission({ registration, hackathon, showResults, busy, onSubmit }) {
  const rounds = hackathon.rounds?.length
    ? hackathon.rounds
    : [{
        name: 'Final submission',
        starts_at: hackathon.starts_at,
        ends_at: hackathon.ends_at,
        submission_deadline: hackathon.ends_at,
      }]

  return (
    <div className="portal-hackathon-register">
      <span className="portal-inline-meta"><Check size={14} /> Registered · {registration.team_name}</span>
      {rounds.map((round) => {
        const submission = registration.submissions.find((entry) => entry.round_name === round.name)
        const startsAt = round.starts_at ? new Date(round.starts_at) : null
        const deadline = round.submission_deadline || round.ends_at || hackathon.ends_at
        const isOpen = (!startsAt || startsAt <= new Date()) && (!deadline || new Date(deadline) >= new Date())
        return (
          <HackathonRoundSubmission
            key={round.name}
            round={round}
            submission={submission}
            showResults={showResults}
            isOpen={isOpen}
            busy={busy}
            onSubmit={(payload) => onSubmit({ ...payload, round_name: round.name })}
          />
        )
      })}
    </div>
  )
}

function HackathonRoundSubmission({ round, submission, showResults, isOpen, busy, onSubmit }) {
  const [submissionUrl, setSubmissionUrl] = useState(submission?.submission_url || '')
  const [submissionNotes, setSubmissionNotes] = useState(submission?.submission_notes || '')

  useEffect(() => {
    setSubmissionUrl(submission?.submission_url || '')
    setSubmissionNotes(submission?.submission_notes || '')
  }, [submission?.id, submission?.submission_url, submission?.submission_notes])

  if (!isOpen && !submission) {
    return (
      <div className="portal-submission-round">
        <strong>{round.name}</strong>
        <span className="portal-inline-meta">Submission closed · due {formatDate(round.submission_deadline || round.ends_at)}</span>
      </div>
    )
  }

  return (
    <form className="portal-submission-round" onSubmit={(event) => {
      event.preventDefault()
      onSubmit({ submission_url: submissionUrl, submission_notes: submissionNotes })
    }}>
      <div className="portal-submission-round-heading">
        <strong>{round.name}</strong>
        {showResults && submission?.evaluation_status && <StatusBadge status={submission.evaluation_status} />}
      </div>
      {round.submission_deadline && <span className="portal-inline-meta">Due {formatDate(round.submission_deadline)}</span>}
      <label>Submission URL<input required type="url" value={submissionUrl} onChange={(event) => setSubmissionUrl(event.target.value)} placeholder="https://…" disabled={!isOpen} /></label>
      <label>Notes<textarea rows={2} value={submissionNotes} onChange={(event) => setSubmissionNotes(event.target.value)} placeholder="Add submission notes" disabled={!isOpen} /></label>
      {showResults && submission?.evaluation_notes && <span className="portal-inline-meta">Evaluator feedback: {submission.evaluation_notes}</span>}
      {isOpen && <button className="portal-card-action" type="submit" disabled={busy}>{submission ? 'Update submission' : 'Submit round'}</button>}
    </form>
  )
}

function DataBars({ title, rows, empty }) {
  const maximum = Math.max(1, ...rows.map((row) => row.value))
  return (
    <section className="portal-data-chart">
      <h3>{title}</h3>
      {rows.length ? rows.map((row) => (
        <div className="portal-data-bar-row" key={row.label}>
          <span>{row.label}</span>
          <div className="portal-data-bar-track"><i style={{ width: `${Math.max(row.value > 0 ? 4 : 0, (row.value / maximum) * 100)}%` }} /></div>
          <strong>{row.value}</strong>
        </div>
      )) : <p>{empty}</p>}
    </section>
  )
}
