import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, ArrowUpRight, BarChart3, Bell, Blocks, Brain, Check, Cloud, Code2, Cpu, Database, Download, FileText, Flag, Globe, Lightbulb, Plus, Search, Shield, ShieldCheck, Smartphone, UsersRound } from 'lucide-react'
import { portalApi } from '../lib/portalApi.js'
import EventCertificateWorkspace from './EventCertificateWorkspace.jsx'

const studentTabs = [
  ['explore', 'Explore'], ['teams', 'My teams'], ['problems', 'Problem statements'],
  ['leaderboard', 'Leaderboard'], ['certificates', 'Certificates'], ['feedback', 'Feedback'], ['notifications', 'Notifications'],
]
const leadTabs = [
  ['overview', 'Overview', BarChart3], ['teams', 'Teams', UsersRound], ['problems', 'Problem statements', FileText],
  ['rounds', 'Rounds & Submissions', ShieldCheck], ['leaderboard', 'Results', Flag],
  ['payments', 'Payments', Database], ['certificates', 'Certificates', Download], ['feedback', 'Feedback', FileText],
]

function eventStatus(hackathon) {
  const now = Date.now()
  if (new Date(hackathon.ends_at).getTime() < now) return 'Completed'
  if (new Date(hackathon.starts_at).getTime() <= now) return 'Ongoing'
  return 'Upcoming'
}

function dateLabel(value) {
  if (!value) return 'Date to be announced'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Date to be announced' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

function feedbackOptions(question) {
  if (Array.isArray(question?.options)) return question.options
  if (typeof question?.options === 'string') {
    try {
      const parsed = JSON.parse(question.options)
      return Array.isArray(parsed) ? parsed : []
    } catch {
      return []
    }
  }
  return []
}

function teamIdentifier(id) {
  return `TEAM-${String(id).padStart(5, '0')}`
}

function countdownLabel(milliseconds) {
  const seconds = Math.max(0, Math.ceil(milliseconds / 1000))
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  const remainder = seconds % 60
  const clock = [hours, minutes, remainder].map((value) => String(value).padStart(2, '0')).join(':')
  return days ? `${days}d ${clock}` : clock
}

function loadRazorpayCheckout() {
  if (window.Razorpay) return Promise.resolve(true)
  return new Promise((resolve) => {
    const existing = document.querySelector('script[data-razorpay-checkout]')
    if (existing) {
      existing.addEventListener('load', () => resolve(Boolean(window.Razorpay)), { once: true })
      existing.addEventListener('error', () => resolve(false), { once: true })
      return
    }
    const script = document.createElement('script')
    script.src = 'https://checkout.razorpay.com/v1/checkout.js'
    script.async = true
    script.dataset.razorpayCheckout = 'true'
    script.onload = () => resolve(Boolean(window.Razorpay))
    script.onerror = () => resolve(false)
    document.body.appendChild(script)
  })
}

function domainIcon(name) {
  const value = name.toLowerCase()
  if (/ai|machine learning/.test(value)) return Brain
  if (/web/.test(value)) return Globe
  if (/app|mobile/.test(value)) return Smartphone
  if (/cyber|security/.test(value)) return Shield
  if (/data|analytics/.test(value)) return BarChart3
  if (/iot|internet of things/.test(value)) return Cpu
  if (/blockchain/.test(value)) return Blocks
  if (/cloud/.test(value)) return Cloud
  if (/database/.test(value)) return Database
  if (/open innovation/.test(value)) return Lightbulb
  return Code2
}

function DomainPicker({ hackathon, value = [], onChange }) {
  const domains = hackathon?.domains || []
  const multiple = hackathon?.domain_selection_mode === 'multiple'
  if (!domains.length) return <div className="hackathon-domain-picker"><strong>Domain configuration unavailable</strong><p>Please contact the hackathon lead before registering.</p></div>
  if (!multiple) return <div className="hackathon-fixed-domain"><strong>Hackathon domain</strong><span>{domains[0].name}</span><small>Everyone participates in this fixed domain.</small></div>
  const toggle = (id) => onChange([id])
  return <fieldset className="hackathon-domain-picker"><legend>Select one domain</legend><p>Choose exactly one domain to participate in.</p><div className="hackathon-domain-choice-grid">{domains.map((domain) => { const Icon = domainIcon(domain.name); const selected = value.includes(domain.id); return <label className={`hackathon-domain-choice${selected ? ' selected' : ''}`} key={domain.id}><input type="radio" name={`domain-${hackathon.id}`} checked={selected} onChange={() => toggle(domain.id)} /><Icon size={20} /><span>{domain.name}</span><i aria-hidden="true">{selected ? '✓' : ''}</i></label> })}</div></fieldset>
}

export default function HackathonWorkspace({
  hackathons = [], activity = [], isLead = false, registrations = [], hackathonSubmissions = [], user, onReload, onEditHackathon,
}) {
  const [tab, setTab] = useState(isLead ? 'overview' : 'explore')
  const [selectedId, setSelectedId] = useState(hackathons[0]?.id || '')
  const [leadDashboardOpen, setLeadDashboardOpen] = useState(false)
  const [teamDetail, setTeamDetail] = useState(null)
  const [selectedLeadRound, setSelectedLeadRound] = useState(null)
  const [selectedLeadSubmission, setSelectedLeadSubmission] = useState(null)
  const [submissionReviewTab, setSubmissionReviewTab] = useState('submission')
  const [evaluationDraft, setEvaluationDraft] = useState({})
  const [teams, setTeams] = useState([])
  const [problems, setProblems] = useState([])
  const [leaderboard, setLeaderboard] = useState(null)
  const [certificates, setCertificates] = useState([])
  const [feedbackForm, setFeedbackForm] = useState(null)
  const [feedbackStats, setFeedbackStats] = useState(null)
  const [feedbackLoading, setFeedbackLoading] = useState(false)
  const [feedbackDraft, setFeedbackDraft] = useState({})
  const [feedbackResponse, setFeedbackResponse] = useState(null)
  const [feedbackResponseStatus, setFeedbackResponseStatus] = useState('all')
  const [feedbackTeamFilter, setFeedbackTeamFilter] = useState('')
  const [feedbackSearch, setFeedbackSearch] = useState('')
  const [feedbackOrdering, setFeedbackOrdering] = useState('-submitted_at')
  const [feedbackDetail, setFeedbackDetail] = useState(null)
  const [notifications, setNotifications] = useState([])
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [inviteCode, setInviteCode] = useState('')
  const [teamName, setTeamName] = useState('')
  const [paymentDraft, setPaymentDraft] = useState(null)
  const [leadPayments, setLeadPayments] = useState({ results: [], summary: {} })
  const [paymentHackathonFilter, setPaymentHackathonFilter] = useState('')
  const [paymentStatusFilter, setPaymentStatusFilter] = useState('')
  const [paymentTeamFilter, setPaymentTeamFilter] = useState('')
  const [domainSelections, setDomainSelections] = useState({})
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('All')
  const [teamDomainFilter, setTeamDomainFilter] = useState('')
  const [teamProblemFilter, setTeamProblemFilter] = useState('')
  const [teamSubmissionFilter, setTeamSubmissionFilter] = useState('')
  const [detailId, setDetailId] = useState(null)
  const emptyProblemDraft = { title: '', category: '', difficulty: 'intermediate', description: '', constraints: '', deliverables: '', submission_requirements: '', domain_id: '' }
  const [problemDraft, setProblemDraft] = useState(emptyProblemDraft)
  const [editingProblemId, setEditingProblemId] = useState(null)
  const [problemFile, setProblemFile] = useState(null)
  const selected = hackathons.find((item) => String(item.id) === String(selectedId)) || hackathons[0]
  const myRegistrations = Array.isArray(activity) ? activity : activity?.hackathons || []
  const currentRegistration = myRegistrations.find((entry) => entry.hackathon.id === selected?.id)
  const navigation = isLead ? leadTabs : studentTabs
  const domainsFor = (id) => domainSelections[String(id)] || []
  const setDomainsFor = (id, ids) => setDomainSelections((current) => ({ ...current, [String(id)]: ids }))
  const hasDomainSelection = (item) => Boolean(item?.domains?.length && (item.domain_selection_mode === 'single' || domainsFor(item.id).length === 1))

  useEffect(() => {
    if (!selected && hackathons[0]) setSelectedId(hackathons[0].id)
  }, [hackathons, selected])

  useEffect(() => {
    setSelectedLeadRound(null)
    setSelectedLeadSubmission(null)
  }, [selected?.id])

  async function loadWorkspace() {
    if (!selected) {
      setTeams([]); setProblems([]); setLeaderboard(null); setCertificates([])
      if (!isLead) {
        try { setNotifications(await portalApi('/api/hackathon-notifications/')) } catch { setNotifications([]) }
      }
      return
    }
    setLoading(true)
    const tasks = [
      ['teams', `/api/hackathons/${selected.id}/teams/`],
      ['problems', `/api/hackathons/${selected.id}/problems/`],
      ['certificates', `/api/hackathons/${selected.id}/certificates/`],
    ]
    if (selected.results_published) tasks.push(['leaderboard', `/api/hackathons/${selected.id}/leaderboard/`])
    if (!isLead) tasks.push(['notifications', '/api/hackathon-notifications/'])
    const results = await Promise.all(tasks.map(async ([key, path]) => {
      try { return [key, await portalApi(path)] } catch { return [key, key === 'leaderboard' ? null : []] }
    }))
    const next = Object.fromEntries(results)
    setTeams(next.teams || [])
    setProblems(next.problems || [])
    setCertificates(next.certificates || [])
    setLeaderboard(next.leaderboard || null)
    setNotifications(next.notifications || [])
    setLoading(false)
  }

  useEffect(() => { loadWorkspace() }, [selected?.id, selected?.results_published, isLead])
  useEffect(() => {
    if (!isLead || tab !== 'payments') return
    const query = new URLSearchParams()
    if (paymentHackathonFilter) query.set('hackathon', paymentHackathonFilter)
    if (paymentTeamFilter) query.set('team', paymentTeamFilter)
    if (paymentStatusFilter) query.set('status', paymentStatusFilter)
    portalApi(`/api/lead/payments/?${query.toString()}`)
      .then(setLeadPayments)
      .catch((loadError) => setError(loadError.message || 'Unable to load payment records.'))
  }, [isLead, tab, paymentHackathonFilter, paymentTeamFilter, paymentStatusFilter])
  useEffect(() => {
    setFeedbackForm(null)
    setFeedbackStats(null)
    setFeedbackResponse(null)
    setFeedbackDetail(null)
    setFeedbackDraft({})
  }, [selected?.id, isLead])
  const workspaceLoader = useRef(loadWorkspace)
  const parentReload = useRef(onReload)
  workspaceLoader.current = loadWorkspace
  parentReload.current = onReload
  useEffect(() => {
    if (isLead || !selected) return undefined
    let pending = false
    const timer = window.setInterval(async () => {
      if (pending) return
      pending = true
      try {
        await Promise.all([workspaceLoader.current(), parentReload.current?.()])
      } finally {
        pending = false
      }
    }, 15000)
    return () => window.clearInterval(timer)
  }, [isLead, selected?.id])

  async function act(action, success) {
    setBusy(true); setError(''); setNotice('')
    try {
      await action()
      if (success) setNotice(success)
      await loadWorkspace()
      if (onReload) await onReload()
    } catch (actionError) {
      setError(actionError.message || 'The request could not be completed.')
    } finally { setBusy(false) }
  }

  async function loadFeedback() {
    if (!selected) return
    setFeedbackLoading(true)
    try {
      if (isLead) {
        const query = new URLSearchParams({
          status: feedbackResponseStatus,
          ordering: feedbackOrdering,
        })
        if (feedbackTeamFilter) query.set('team', feedbackTeamFilter)
        if (feedbackSearch.trim()) query.set('search', feedbackSearch.trim())
        const [form, stats] = await Promise.all([
          portalApi(`/api/hackathons/${selected.id}/feedback/`),
          portalApi(`/api/hackathons/${selected.id}/feedback/responses/?${query.toString()}`),
        ])
        setFeedbackForm(form)
        setFeedbackStats(stats)
      } else {
        if (currentRegistration?.payment_status !== 'confirmed') {
          setFeedbackResponse({ available: false, status: 'not_registered' })
          setFeedbackForm(null)
          return
        }
        const result = await portalApi(`/api/hackathons/${selected.id}/feedback/respond/`)
        setFeedbackResponse(result)
        setFeedbackForm(result.form || null)
        setFeedbackDraft({})
      }
    } catch (feedbackError) {
      setError(feedbackError.message || 'Unable to load hackathon feedback.')
    } finally {
      setFeedbackLoading(false)
    }
  }

  const feedbackLoader = useRef(loadFeedback)
  feedbackLoader.current = loadFeedback

  async function feedbackAction(action, success) {
    setBusy(true); setError(''); setNotice('')
    try {
      await action()
      setNotice(success)
      await loadFeedback()
    } catch (actionError) {
      setError(actionError.message || 'The feedback request could not be completed.')
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    if (tab !== 'feedback' || !selected) return undefined
    const timer = window.setTimeout(() => feedbackLoader.current(), isLead ? 250 : 0)
    return () => window.clearTimeout(timer)
  }, [
    tab, selected?.id, isLead, feedbackResponseStatus, feedbackTeamFilter,
    feedbackSearch, feedbackOrdering,
  ])

  const filteredHackathons = useMemo(() => hackathons.filter((item) => {
    const matchesSearch = `${item.title} ${item.theme || ''} ${(item.domains || []).map((domain) => domain.name).join(' ')} ${item.description}`.toLowerCase().includes(search.toLowerCase())
    const actualStatus = item.is_published ? eventStatus(item) : 'Unpublished'
    const matchesStatus = statusFilter === 'All' || actualStatus === statusFilter
    return matchesSearch && matchesStatus
  }), [hackathons, search, statusFilter])
  const teamDomainOptions = [...new Map(teams.map((team) => team.selected_domain).filter(Boolean).map((domain) => [domain.id, domain])).values()]
  const teamProblemOptions = [...new Map(teams.map((team) => team.selected_problem_statement).filter(Boolean).map((problem) => [problem.id, problem])).values()]
  const teamSubmissionStatuses = [...new Set(teams.flatMap((team) => (team.submissions || []).map((submission) => submission.status).filter(Boolean)))].sort()
  const filteredTeams = teams.filter((team) => {
    const hasSubmission = Boolean(team.submissions?.length)
    return (!teamDomainFilter || String(team.selected_domain?.id || '') === teamDomainFilter)
      && (!teamProblemFilter || String(team.selected_problem_statement?.id || '') === teamProblemFilter)
      && (!teamSubmissionFilter || (teamSubmissionFilter === 'none' ? !hasSubmission : team.submissions?.some((submission) => submission.status === teamSubmissionFilter)))
  })

  async function createTeam(event, hackathonId = selected?.id) {
    event?.preventDefault()
    const eventInfo = hackathons.find((item) => String(item.id) === String(hackathonId))
    if (!hasDomainSelection(eventInfo)) { setError('Choose a domain before registering.'); return }
    await act(async () => {
      const teamLabel = eventInfo?.allow_teams ? teamName : `${user?.full_name || 'Solo participant'} (solo)`
      const selectedDomainIds = eventInfo.domain_selection_mode === 'single' ? [] : domainsFor(hackathonId)
      const result = await portalApi(`/api/hackathons/${hackathonId}/teams/`, { method: 'POST', body: JSON.stringify({ name: teamLabel, selected_domain_ids: selectedDomainIds }) })
      setTeamName('')
      setInviteCode(result.invite_code || '')
      setSelectedId(hackathonId)
      setTab('teams')
    }, 'Team created. Share the one-time invite code with your teammates.')
  }

  async function joinTeam(event) {
    event.preventDefault()
    await act(async () => {
      const team = await portalApi('/api/hackathons/teams/join/', { method: 'POST', body: JSON.stringify({ invite_code: inviteCode }) })
      setInviteCode('')
      setSelectedId(team.hackathon)
    }, 'You joined the team.')
  }

  async function preparePayment(team) {
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await portalApi(`/api/teams/${team.id}/payment/order/`, { method: 'POST', body: JSON.stringify({}) })
      setPaymentDraft({ ...result, teamId: team.id })
      await loadWorkspace()
    } catch (paymentError) {
      setError(paymentError.message || 'Unable to prepare the payment. Check its status and retry.')
    } finally { setBusy(false) }
  }

  async function refreshPayment(team, quiet = false) {
    if (!quiet) { setBusy(true); setError(''); setNotice('') }
    try {
      const result = await portalApi(`/api/teams/${team.id}/payment/status/`)
      setPaymentDraft((current) => current?.teamId === team.id ? { ...current, payment: result.payment } : current)
      if (result.payment.status === 'successful') setNotice('Payment verified. Your team registration is confirmed.')
      await loadWorkspace()
      return result.payment
    } catch (paymentError) {
      if (!quiet) setError(paymentError.message || 'Unable to verify payment status right now.')
    } finally { if (!quiet) setBusy(false) }
  }

  async function startPaymentCheckout() {
    if (!paymentDraft?.payment?.razorpay_order_id) return
    const loaded = await loadRazorpayCheckout()
    if (!loaded) { setError('Razorpay Checkout could not load. Check your connection and try again.'); return }
    const { payment, key_id: keyId, checkout_name: checkoutName, description } = paymentDraft
    const checkout = new window.Razorpay({
      key: keyId,
      amount: payment.amount_paise,
      currency: payment.currency,
      name: 'SLTC Member Portal',
      description: `${checkoutName} · ${description}`,
      order_id: payment.razorpay_order_id,
      prefill: { name: user?.full_name || '', email: user?.email || '' },
      config: {
        display: {
          hide: [{ method: 'upi', flows: ['collect'] }],
        },
      },
      theme: { color: '#122f59' },
      handler: async (response) => {
        setBusy(true); setError('')
        try {
          const verified = await portalApi(`/api/teams/${paymentDraft.teamId}/payment/verify/`, { method: 'POST', body: JSON.stringify(response) })
          setPaymentDraft((current) => ({ ...current, payment: verified.payment }))
          setNotice(verified.payment.status === 'successful' ? 'Payment verified. Your team registration is confirmed.' : 'Payment received and is being verified. Your team remains reserved.')
          await loadWorkspace(); await onReload?.()
        } catch (verifyError) {
          setError(verifyError.message || 'Payment is not confirmed yet. Use Check payment status to reconcile it safely.')
        } finally { setBusy(false) }
      },
      modal: { ondismiss: async () => {
        const latest = await refreshPayment({ id: paymentDraft.teamId }, true)
        if (latest?.status !== 'successful') {
          setNotice('Checkout was closed. Check payment status before retrying; your team stays reserved until payment is verified.')
        }
      } },
    })
    checkout.on('payment.failed', async () => {
      const latest = await refreshPayment({ id: paymentDraft.teamId }, true)
      if (latest?.status !== 'successful') {
        setError('This payment attempt was not confirmed. Your team is still reserved; check status or safely retry.')
      }
    })
    checkout.open()
  }

  async function refundPayment(payment) {
    const reason = window.prompt(`Reason for full refund to ${payment.team_name}:`, '')
    if (reason === null) return
    if (!window.confirm(`Initiate a full refund of ₹${(payment.amount_paise / 100).toFixed(2)}?`)) return
    setBusy(true); setError(''); setNotice('')
    try {
      const refund = await portalApi(`/api/payments/${payment.id}/refund/`, { method: 'POST', body: JSON.stringify({ reason }) })
      setNotice(refund.status === 'processed' ? 'Refund processed and recorded.' : 'Refund request sent. Its status will update when Razorpay confirms it.')
      const query = new URLSearchParams()
      if (paymentHackathonFilter) query.set('hackathon', paymentHackathonFilter)
      if (paymentTeamFilter) query.set('team', paymentTeamFilter)
      if (paymentStatusFilter) query.set('status', paymentStatusFilter)
      const updated = await portalApi(`/api/lead/payments/?${query.toString()}`)
      setLeadPayments(updated)
    } catch (refundError) {
      setError(refundError.message || 'Unable to initiate the refund.')
      const query = new URLSearchParams()
      if (paymentHackathonFilter) query.set('hackathon', paymentHackathonFilter)
      if (paymentTeamFilter) query.set('team', paymentTeamFilter)
      if (paymentStatusFilter) query.set('status', paymentStatusFilter)
      try {
        setLeadPayments(await portalApi(`/api/lead/payments/?${query.toString()}`))
      } catch {
        // Preserve the original refund error; the next normal refresh can reload the report.
      }
    } finally { setBusy(false) }
  }

  async function createProblem(event) {
    event.preventDefault()
    const domainId = selected?.domain_selection_mode === 'single'
      ? selected.domains?.[0]?.id
      : Number(problemDraft.domain_id)
    if (!domainId) { setError('Choose the domain for this problem statement.'); return }
    await act(async () => {
      const existing = problems.find((problem) => problem.id === editingProblemId)
      let body = { ...problemDraft, domain_id: Number(domainId), is_published: existing?.is_published ?? false }
      if (problemFile) {
        const form = new FormData()
        Object.entries(body).forEach(([key, value]) => form.append(key, value))
        form.append('reference_file', problemFile)
        body = form
      }
      await portalApi(editingProblemId ? `/api/problem-statements/${editingProblemId}/` : `/api/hackathons/${selected.id}/problems/`, { method: editingProblemId ? 'PATCH' : 'POST', body })
      setProblemDraft(emptyProblemDraft)
      setEditingProblemId(null)
      setProblemFile(null)
    }, editingProblemId ? 'Problem statement updated.' : 'Problem statement saved as a draft.')
  }

  function editProblem(problem) {
    setEditingProblemId(problem.id)
    setProblemDraft({
      title: problem.title || '', category: problem.category || '', difficulty: problem.difficulty || 'intermediate',
      description: problem.description || '', constraints: problem.constraints || '', deliverables: problem.deliverables || '',
      submission_requirements: problem.submission_requirements || '', domain_id: String(problem.domain?.id || ''),
    })
    setProblemFile(null)
  }

  const detailHackathon = detailId ? hackathons.find((item) => String(item.id) === String(detailId)) : null

  const renderExplore = () => {
    if (isLead) {
      return (
        <>
          <div className="hackathon-toolbar">
            <label className="portal-search"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search hackathons or domains" /></label>
            <select className="hackathon-filter" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="Filter hackathons by status">
              {['All', 'Upcoming', 'Ongoing', 'Completed', 'Unpublished'].map((value) => <option key={value}>{value}</option>)}
            </select>
          </div>
          {filteredHackathons.length === 0 ? <div className="portal-empty"><strong>No hackathons match</strong><p>Change the search or status filter.</p></div> : (
            <div className="hackathon-listing-grid">
              {filteredHackathons.map((item) => {
                const status = item.is_published ? eventStatus(item) : 'Unpublished'
                const teamCount = teams.length && selected?.id === item.id ? teams.length : registrations.filter((entry) => entry.hackathon.id === item.id).length
                return (
                  <article className="hackathon-listing-card hackathon-lead-listing-card" key={item.id}>
                    <div className="hackathon-listing-banner-wrap">
                      {item.banner_download ? <img className="hackathon-listing-banner" src={item.banner_download} alt={`${item.title} banner`} /> : <div className="hackathon-listing-banner hackathon-listing-banner-placeholder">{item.theme || 'SLTC HACKATHON'}</div>}
                      <span className={`portal-status-badge status-${status.toLowerCase()}${status === 'Ongoing' ? ' status-live' : ''}`}>{status}</span>
                    </div>
                    <div className="hackathon-listing-copy">
                      <h2>{item.title}</h2>
                      <p>{item.short_description || item.description}</p>
                      <div className="hackathon-listing-dates">
                        <span><strong>Event</strong>{dateLabel(item.starts_at)} — {dateLabel(item.ends_at)}</span>
                        {item.registration_deadline && <span><strong>Registration closes</strong>{dateLabel(item.registration_deadline)}</span>}
                      </div>
                      <div className="hackathon-listing-stats"><span><strong>{teamCount}</strong> teams</span><span><strong>{item.rounds?.length || 0}</strong> rounds</span></div>
                      <button type="button" className="portal-primary-button" onClick={() => { setSelectedId(item.id); setLeadDashboardOpen(true); setTab('overview'); setTeamDetail(null) }}>View / Manage</button>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
        </>
      )
    }
    if (detailHackathon) {
      const registration = myRegistrations.find((entry) => entry.hackathon.id === detailHackathon.id)
      const status = eventStatus(detailHackathon)
      const registrationClosed = (detailHackathon.registration_opens_at && new Date(detailHackathon.registration_opens_at) > new Date()) || (detailHackathon.registration_deadline && new Date(detailHackathon.registration_deadline) < new Date())
      const rules = (detailHackathon.rules || '').split(/\r?\n/).map((rule) => rule.trim()).filter(Boolean)
      return (
        <div className="hackathon-details-page">
          <button type="button" className="portal-secondary-button hackathon-back-button" onClick={() => setDetailId(null)}>← Back to Hackathons</button>
          <div className="hackathon-details-hero">
            {detailHackathon.banner_download && <div className="hackathon-details-banner"><img src={detailHackathon.banner_download} alt={`${detailHackathon.title} banner`} /></div>}
            <div className="hackathon-details-hero-copy"><span className="portal-kicker">{detailHackathon.theme || 'SLTC HACKATHON'}</span><h1>{detailHackathon.title}</h1><p>{detailHackathon.short_description || detailHackathon.description}</p><span className={`portal-status-badge status-${status.toLowerCase()}`}>{status}</span></div>
          </div>
          <div className="hackathon-details-grid">
            <section className="hackathon-detail-section overview"><span className="portal-kicker">HACKATHON OVERVIEW</span><h2>About the event</h2><p>{detailHackathon.description}</p><div className="hackathon-meta-row"><span><strong>Venue / format</strong>{detailHackathon.venue_or_mode || 'To be announced'}</span><span><strong>Status</strong>{status}</span></div></section>
            <section className="hackathon-detail-section dates"><span className="portal-kicker">IMPORTANT DATES</span><h2>Schedule</h2><div className="hackathon-detail-timeline"><span><strong>Registration opens</strong>{dateLabel(detailHackathon.registration_opens_at)}</span><span><strong>Registration closes</strong>{dateLabel(detailHackathon.registration_deadline)}</span><span><strong>Hackathon starts</strong>{dateLabel(detailHackathon.starts_at)}</span><span><strong>Hackathon ends</strong>{dateLabel(detailHackathon.ends_at)}</span><span><strong>Problem statements reveal</strong>{dateLabel(detailHackathon.problem_statement_reveal_at)}</span></div></section>
            <section className="hackathon-detail-section domains"><span className="portal-kicker">DOMAIN INFORMATION</span><h2>{detailHackathon.domain_selection_mode === 'single' ? 'Fixed domain' : 'Choose one domain'}</h2>{detailHackathon.domain_selection_mode === 'single' ? <div className="hackathon-fixed-domain"><strong>Hackathon domain</strong><span>{detailHackathon.domains?.[0]?.name || 'Not configured'}</span><small>Everyone works on this fixed domain.</small></div> : <div className="hackathon-detail-domain-list">{detailHackathon.domains?.map((domain) => <button type="button" className={`hackathon-domain-choice${domainsFor(detailHackathon.id).includes(domain.id) ? ' selected' : ''}`} key={domain.id} onClick={() => setDomainsFor(detailHackathon.id, [domain.id])}><span>{domain.name}</span><i>{domainsFor(detailHackathon.id).includes(domain.id) ? '✓' : ''}</i></button>)}</div>}</section>
            <section className="hackathon-detail-section problems"><span className="portal-kicker">PROBLEM STATEMENT REVEAL</span><h2>Challenge briefs</h2>{detailHackathon.problem_statement_reveal_at && Date.parse(detailHackathon.problem_statement_reveal_at) > Date.now() ? <ProblemStatementCountdown revealAt={detailHackathon.problem_statement_reveal_at} onUnlock={loadWorkspace} /> : <p>Published problem statements are available in the Problem Statements tab after team registration.</p>}</section>
            <section className="hackathon-detail-section participation"><span className="portal-kicker">PARTICIPATION DETAILS</span><h2>How to participate</h2><p>{[detailHackathon.allow_solo && 'Individual participation', detailHackathon.allow_teams && `Teams of ${detailHackathon.min_team_size}–${detailHackathon.max_team_size} students`].filter(Boolean).join(' · ') || 'Registration unavailable'}</p>{detailHackathon.eligibility && <p><strong>Eligibility:</strong> {detailHackathon.eligibility}</p>}<p><strong>Registration:</strong> Register from this hackathon once the registration window is open.</p></section>
            <section className="hackathon-detail-section requirements"><span className="portal-kicker">REQUIREMENTS</span><h2>Prepare</h2><p>{detailHackathon.participant_requirements || 'No additional requirements have been announced.'}</p></section>
            <section className="hackathon-detail-section rules"><span className="portal-kicker">RULES AND GUIDELINES</span><h2>Rules</h2>{rules.length ? <ol>{rules.map((rule, index) => <li key={`${index}-${rule}`}>{rule.replace(/^[-•*]\s*/, '')}</li>)}</ol> : <p>No additional rules have been announced.</p>}</section>
            <section className="hackathon-detail-section prizes"><span className="portal-kicker">PRIZES AND REWARDS</span><h2>Recognition</h2><p>{detailHackathon.prize_details || 'Prize details have not been announced.'}</p></section>
            <section className="hackathon-detail-section rounds"><span className="portal-kicker">ROUNDS AND SUBMISSIONS</span><h2>Competition schedule</h2>{detailHackathon.rounds?.length ? <RoundSchedule rounds={detailHackathon.rounds} /> : <p>Round details have not been announced.</p>}</section>
          </div>
          {!isLead && <div className="hackathon-details-register"><div><strong>Ready to participate?</strong><p>{detailHackathon.allow_teams ? 'Create a hackathon-specific team or join using an invite code.' : 'Register as an individual participant.'}</p></div>{registration ? <button className="portal-primary-button" onClick={() => { setSelectedId(detailHackathon.id); setDetailId(null); setTab('teams') }}>Open team and rounds</button> : <button className="portal-primary-button" disabled={registrationClosed || !hasDomainSelection(detailHackathon)} onClick={() => detailHackathon.allow_teams ? (setSelectedId(detailHackathon.id), setDetailId(null), setTab('teams')) : createTeam(null, detailHackathon.id)}>{registrationClosed ? 'Registration closed' : detailHackathon.allow_teams ? 'Create or join team' : 'Register solo'}</button>}</div>}
        </div>
      )
    }

    return (
      <>
        <div className="hackathon-toolbar">
          <label className="portal-search"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search hackathons or domains" /></label>
          <select className="hackathon-filter" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="Filter hackathons by status">
            {['All', 'Upcoming', 'Ongoing', 'Completed'].map((value) => <option key={value}>{value}</option>)}
          </select>
        </div>
        {filteredHackathons.length === 0 ? <div className="portal-empty"><strong>No hackathons yet</strong><p>Published events will appear here when the SLTC leads announce them.</p></div> : (
          <div className="hackathon-listing-grid">
            {filteredHackathons.map((item) => (
              <article className="hackathon-listing-card" key={item.id}>
                <div className="hackathon-listing-banner-wrap">
                  {item.banner_download ? <img className="hackathon-listing-banner" src={item.banner_download} alt={`${item.title} banner`} /> : <div className="hackathon-listing-banner hackathon-listing-banner-placeholder">{item.theme || 'SLTC HACKATHON'}</div>}
                  <span className={`portal-status-badge status-${eventStatus(item).toLowerCase()}${eventStatus(item) === 'Ongoing' ? ' status-live' : ''}`}>{eventStatus(item)}</span>
                </div>
                <div className="hackathon-listing-copy">
                  <h2>{item.title}</h2>
                  <p className="hackathon-listing-description">{item.short_description || item.description}</p>
                  <div className="hackathon-listing-dates">
                    <span><strong>Event dates</strong>{dateLabel(item.starts_at)} — {dateLabel(item.ends_at)}</span>
                    {item.registration_deadline && <span><strong>Registration closes</strong>{dateLabel(item.registration_deadline)}</span>}
                  </div>
                  {item.domains?.length > 0 && <div className="hackathon-listing-domains"><strong>Available domains</strong><div>{item.domains.map((domain) => <span key={domain.id}>{domain.name}</span>)}</div></div>}
                  {myRegistrations.some((entry) => entry.hackathon.id === item.id)
                    ? <span className="hackathon-registration-status">Registered — participation active</span>
                    : <span className="hackathon-registration-status">Registration available</span>}
                  <button type="button" className="portal-primary-button" onClick={() => { setDetailId(item.id); setSelectedId(item.id); setTab('explore') }}>
                    {myRegistrations.some((entry) => entry.hackathon.id === item.id) ? 'Continue Participation' : 'View Details'}
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </>
    )
  }

  const renderTeams = () => (
    <div className="hackathon-workspace-panel">
      <div className="hackathon-workspace-heading"><div><span className="portal-kicker">TEAM SPACE</span><h3>{selected ? selected.title : 'Select a hackathon'}</h3></div>
        <select className="hackathon-filter" value={selectedId || ''} onChange={(event) => setSelectedId(event.target.value)} aria-label="Choose hackathon">
          {hackathons.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
      </div>
      {!isLead && !currentRegistration && selected?.allow_teams && (
        <div className="hackathon-join-panel"><UsersRound size={20} /><div><strong>Join an existing team</strong><span>Ask the team lead for a current invite code.</span></div>
          <p className="hackathon-team-domain-note">Joining a team uses the domain selected by its team lead.</p>
          <form onSubmit={joinTeam}><input required value={inviteCode} onChange={(event) => setInviteCode(event.target.value)} placeholder="Team invite code" /><button className="portal-primary-button" disabled={busy}>Join team</button></form>
        </div>
      )}
      <div className="hackathon-team-layout">
      <aside className="hackathon-team-filters" aria-label="Team filters">
        <span className="portal-kicker">FILTER TEAMS</span>
        <label>Domain<select className="hackathon-filter" value={teamDomainFilter} onChange={(event) => setTeamDomainFilter(event.target.value)}><option value="">All domains</option>{teamDomainOptions.map((domain) => <option key={domain.id} value={domain.id}>{domain.name}</option>)}</select></label>
        <label>Problem statement<select className="hackathon-filter" value={teamProblemFilter} onChange={(event) => setTeamProblemFilter(event.target.value)}><option value="">All problem statements</option>{teamProblemOptions.map((problem) => <option key={problem.id} value={problem.id}>{problem.title}</option>)}</select></label>
        <label>Submission status<select className="hackathon-filter" value={teamSubmissionFilter} onChange={(event) => setTeamSubmissionFilter(event.target.value)}><option value="">All submission status</option><option value="none">No submissions</option>{teamSubmissionStatuses.map((status) => <option key={status} value={status}>{status.replaceAll('_', ' ')}</option>)}</select></label>
        <button type="button" className="portal-secondary-button" onClick={() => { setTeamDomainFilter(''); setTeamProblemFilter(''); setTeamSubmissionFilter('') }}>Clear filters</button>
      </aside>
      {loading ? <div className="portal-loading-inline">Loading team data…</div> : filteredTeams.length ? (
        <div className="hackathon-team-grid">{filteredTeams.map((team) => (
          <article className="hackathon-team-card" key={team.id} onClick={() => isLead && setTeamDetail(team)}>
            <div className="hackathon-team-card-heading"><div><span className="portal-kicker">HACKATHON TEAM</span><h4>{team.name}</h4></div>{team.payment?.status && <span className={`portal-status-badge status-${team.payment.status}`}>{team.payment.status.replaceAll('_', ' ')}</span>}</div>
            <div className="hackathon-team-id"><span>Team ID</span><code>{teamIdentifier(team.id)}</code></div>
            <p className="hackathon-team-created">Registered · {dateLabel(team.created_at)}</p>
            {(team.selected_domain || team.selected_domains?.length > 0) && <p className="hackathon-selected-domains"><strong>Domain</strong>{team.selected_domain?.name || team.selected_domains.map((domain) => domain.name).join(', ')}</p>}
            <p className="hackathon-team-problem"><strong>Problem statement</strong>{team.selected_problem_statement?.title || 'Not selected'}</p>
            {isLead ? <button type="button" className="portal-secondary-button hackathon-team-view" onClick={(event) => { event.stopPropagation(); setTeamDetail(team) }}>View details</button> : <>
            <div className="hackathon-team-members">{team.memberships.map((membership) => <span key={membership.id}><UsersRound size={14} /><div>{membership.user.full_name}{membership.is_leader ? ' · Lead' : ''}<small>{membership.user.email}</small></div></span>)}</div>
            {!isLead && (selected?.registration_fee_enabled || team.payment?.amount_paise != null) && <section className="hackathon-payment-panel">
              <div className="hackathon-payment-panel-heading"><div><span className="portal-kicker">TEAM REGISTRATION PAYMENT</span><strong>{team.payment?.status === 'successful' ? 'Payment successful' : team.payment?.status === 'processing' && !team.payment?.order_ready ? 'Payment order needs recovery' : team.payment?.status === 'processing' ? 'Payment processing' : team.payment?.status === 'failed' ? 'Payment failed · safe retry available' : 'Awaiting payment'}</strong></div><span className={`portal-status-badge ${team.payment?.status === 'processing' && !team.payment?.order_ready ? 'status-recovery-needed' : `status-${team.payment?.status || 'pending'}`}`}>{team.payment?.status === 'processing' && !team.payment?.order_ready ? 'Order recovery needed' : (team.payment?.status || 'pending').replaceAll('_', ' ')}</span></div>
              <p>{team.member_count} participant{team.member_count === 1 ? '' : 's'} × ₹{team.payment?.fee_per_person ?? selected.registration_fee_per_person} per person</p>
              {team.payment?.amount_paise != null && <p><strong>Total: ₹{(team.payment.amount_paise / 100).toFixed(2)}</strong></p>}
              {team.payment?.reference && <small>Verified payment reference: {team.payment.reference}</small>}
              {team.payment?.successful_at && <small>Paid {dateLabel(team.payment.successful_at)}</small>}
              {team.leader.id === user?.id && paymentDraft?.teamId === team.id && paymentDraft.payment?.status !== 'successful' && <div className="hackathon-payment-summary"><strong>Review payment</strong><span>{paymentDraft.checkout_name} · {team.name}</span><span>{paymentDraft.payment.participant_count} participant{paymentDraft.payment.participant_count === 1 ? '' : 's'} × ₹{paymentDraft.payment.fee_per_person}</span><b>Total payable · ₹{(paymentDraft.payment.amount_paise / 100).toFixed(2)}</b><p className="hackathon-payment-method-hint">Checkout shows the payment methods available for this device. On supported mobile browsers, choose a UPI app; on desktop, use the displayed UPI QR. Other available methods remain selectable.</p><button type="button" className="portal-primary-button" disabled={busy || !paymentDraft.key_id} onClick={startPaymentCheckout}>Pay now</button></div>}
              {team.payment?.status !== 'successful' && <div className="hackathon-payment-actions">
                {team.leader.id === user?.id && <>
                <button type="button" className="portal-primary-button" disabled={busy || (team.member_count < (selected.min_team_size || 1) && !(team.member_count === 1 && selected.allow_solo))} onClick={() => preparePayment(team)}>{team.payment?.status === 'awaiting_payment' ? 'Review payment' : team.payment?.status === 'failed' || team.payment?.status === 'cancelled' ? 'Prepare safe retry' : 'Continue payment'}</button>
                {team.member_count < (selected.min_team_size || 1) && !(team.member_count === 1 && selected.allow_solo) && <small>Add teammates before preparing payment. The team reservation stays in place.</small>}
                </>}
                {team.payment?.status !== 'awaiting_payment' && <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => refreshPayment(team)}>Check payment status</button>}
              </div>}
            </section>}
            {isLead && selected?.rounds?.length > 0 && <div className="hackathon-team-submissions"><strong>Round status</strong><div className="hackathon-team-round-statuses">{selected.rounds.map((round) => { const submission = team.submissions?.find((item) => item.round_name === round.name); const state = submission?.status || 'not_submitted'; return <div className="hackathon-team-round-status" key={round.name}><span>{round.name}</span><span className={`portal-status-badge ${submission?.status ? `status-${submission.status}` : ''}`}>{state.replaceAll('_', ' ')}</span></div> })}</div></div>}
            {!isLead && selected?.allow_teams && team.leader.id === user?.id && <button className="portal-secondary-button" disabled={busy} onClick={() => act(async () => { const result = await portalApi(`/api/teams/${team.id}/invite/`, { method: 'POST', body: JSON.stringify({}) }); setInviteCode(result.invite_code) }, 'New invite created. Share it before it expires.')}>Create invite code</button>}
            {!isLead && team.leader.id === user?.id && team.memberships.length > 1 && <label className="hackathon-transfer-lead">Transfer leadership<select defaultValue="" onChange={(event) => { if (event.target.value) act(() => portalApi(`/api/teams/${team.id}/leadership/`, { method: 'POST', body: JSON.stringify({ user_id: Number(event.target.value) }) }), 'Team leadership transferred.') }}><option value="" disabled>Select a teammate</option>{team.memberships.filter((member) => member.user.id !== user?.id).map((member) => <option key={member.user.id} value={member.user.id}>{member.user.full_name}</option>)}</select></label>}
            {!isLead && team.memberships.some((membership) => membership.user.id === user?.id) && <button className="portal-secondary-button" disabled={busy} onClick={() => act(() => portalApi(`/api/teams/${team.id}/leave/`, { method: 'POST', body: JSON.stringify({}) }), 'You left the team.')}>Leave team</button>}
            </>}
          </article>
        ))}</div>
      ) : teams.length ? <div className="portal-empty"><strong>No teams match these filters</strong><p>Clear a filter to see the registered teams.</p></div> : isLead ? <div className="portal-empty"><strong>No teams yet</strong><p>Teams appear here after students register.</p></div> : (
        <form onSubmit={createTeam} className="hackathon-create-team-panel">
          <div className="hackathon-create-team-heading"><span className="portal-kicker">PARTICIPATION</span><h3>{selected?.allow_teams ? 'Build something together.' : 'Enter as a solo participant.'}</h3><p>{selected?.allow_teams ? 'Create a team for the selected hackathon, then share its one-time invite code.' : 'Your registration will be saved as an individual entry.'}</p></div>
          <div className="hackathon-create-team-domains"><DomainPicker hackathon={selected} value={selected ? domainsFor(selected.id) : []} onChange={(ids) => selected && setDomainsFor(selected.id, ids)} /></div>
          <div className="hackathon-create-team-actions">
            {selected?.allow_teams && <label>Team name<input required maxLength={120} value={teamName} onChange={(event) => setTeamName(event.target.value)} /></label>}
            <button className="portal-primary-button" disabled={busy || !selected || (!selected.allow_teams && !selected.allow_solo) || !hasDomainSelection(selected)}>{selected?.allow_teams ? 'Create team and register' : 'Register solo'}</button>
          </div>
        </form>
      )}
      </div>
      {inviteCode && <div className="hackathon-invite-result" role="status"><ShieldCheck size={18} /><div><strong>One-time team invite code</strong><code>{inviteCode}</code><span>Share this code privately. It expires after 14 days and can be used once.</span></div><button className="portal-secondary-button" onClick={() => navigator.clipboard?.writeText(inviteCode)}>Copy code</button></div>}
      {currentRegistration && <StudentRounds registration={currentRegistration} hackathon={selected} user={user} busy={busy} refresh={loadWorkspace} report={(message) => setNotice(message)} fail={(message) => setError(message)} />}
    </div>
  )

  const currentTeam = teams.find((team) => team.memberships.some((membership) => membership.user.id === user?.id))
  const revealIsFuture = Boolean(selected?.problem_statement_reveal_at && Date.parse(selected.problem_statement_reveal_at) > Date.now())
  const studentProblems = isLead ? problems : problems.filter((problem) => problem.domain?.id === currentTeam?.selected_domain?.id)

  const renderOverview = () => {
    if (!selected) return <div className="portal-empty"><strong>Select a hackathon</strong></div>
    const domains = selected.domains || []
    const submissionCount = teams.reduce((count, team) => count + (team.submissions?.length || 0), 0)
    const paidCount = teams.filter((team) => team.payment?.status === 'successful').length
    return (
      <div className="hackathon-lead-overview">
        <div className="hackathon-overview-stats">
          <article><span>Registered teams</span><strong>{teams.length}</strong></article>
          <article><span>Domains</span><strong>{domains.length}</strong></article>
          <article><span>Rounds</span><strong>{selected.rounds?.length || 0}</strong></article>
          <article><span>Submissions</span><strong>{submissionCount}</strong></article>
        </div>
        <div className="hackathon-overview-grid">
          <section><span className="portal-kicker">IMPORTANT DATES</span><h3>Event schedule</h3><div className="hackathon-detail-timeline"><span><strong>Registration opens</strong>{dateLabel(selected.registration_opens_at)}</span><span><strong>Registration closes</strong>{dateLabel(selected.registration_deadline)}</span><span><strong>Starts</strong>{dateLabel(selected.starts_at)}</span><span><strong>Ends</strong>{dateLabel(selected.ends_at)}</span></div></section>
          <section><span className="portal-kicker">DOMAIN DISTRIBUTION</span><h3>Participating domains</h3>{domains.length ? <div className="hackathon-overview-domains">{domains.map((domain) => { const count = teams.filter((team) => team.selected_domain?.id === domain.id || team.selected_domains?.some((item) => item.id === domain.id)).length; return <div key={domain.id}><span>{domain.name}</span><strong>{count}</strong></div> })}</div> : <p>No domains configured.</p>}</section>
          {selected.registration_fee_enabled && <section><span className="portal-kicker">PAYMENT COLLECTION</span><h3>Registration payments</h3><div className="hackathon-overview-payment"><div><span>Paid teams</span><strong>{paidCount}</strong></div><div><span>Awaiting / pending</span><strong>{Math.max(0, teams.length - paidCount)}</strong></div></div></section>}
          <section><span className="portal-kicker">ROUND PROGRESS</span><h3>Submission activity</h3>{selected.rounds?.length ? <div className="hackathon-overview-rounds">{selected.rounds.map((round, index) => { const count = teams.filter((team) => team.submissions?.some((submission) => submission.round_name === round.name)).length; return <div key={round.name}><span>Round {index + 1} · {round.name}</span><strong>{count} submitted</strong></div> })}</div> : <p>No rounds configured.</p>}</section>
        </div>
      </div>
    )
  }

  const renderRounds = () => {
    const submissions = hackathonSubmissions.filter((submission) =>
      String(submission.registration?.hackathon?.id || submission.hackathon || '') === String(selected?.id || '')
    )
    const evaluatedCount = submissions.filter((submission) => submission.evaluation_score !== null && submission.evaluation_score !== undefined).length
    const allEvaluated = submissions.length > 0 && evaluatedCount === submissions.length

    async function saveEvaluation(submission) {
      const draft = evaluationDraft[submission.id] || {}
      await act(() => portalApi(`/api/hackathon-submissions/${submission.id}/review/`, {
        method: 'PATCH',
        body: JSON.stringify({
          evaluation_status: draft.evaluation_status || submission.evaluation_status || 'pending',
          evaluation_notes: draft.evaluation_notes ?? submission.evaluation_notes ?? '',
          evaluation_score: draft.evaluation_score ?? submission.evaluation_score,
          score_breakdown: draft.score_breakdown ?? submission.score_breakdown,
          is_resubmission_enabled: draft.is_resubmission_enabled ?? submission.is_resubmission_enabled ?? false,
        }),
      }), 'Evaluation saved.')
    }

    if (selectedLeadSubmission) {
      const submission = submissions.find((entry) => entry.id === selectedLeadSubmission.id) || selectedLeadSubmission
      const round = selected?.rounds?.find((entry) => entry.name === submission.round_name)
      const fields = round?.submission_fields || []
      const values = submission.submission_data || {}
      const draft = evaluationDraft[submission.id] || {}
      const scoreBreakdown = draft.score_breakdown ?? submission.score_breakdown ?? {}
      const scoreTotal = draft.evaluation_score ?? (Object.keys(scoreBreakdown).length
        ? Object.values(scoreBreakdown).reduce((sum, score) => sum + Number(score || 0), 0)
        : submission.evaluation_score ?? 0)
      const teamName = submission.registration?.team?.name || submission.registration?.team_name || 'Individual participant'
      const teamLead = submission.registration?.team?.leader || submission.registration?.user

      return (
        <div className="lead-submission-detail">
          <button className="lead-submission-back" type="button" onClick={() => setSelectedLeadSubmission(null)}>
            <ArrowLeft size={17} /> Back to round teams
          </button>
          <header className="lead-submission-detail-heading">
            <span className="portal-kicker">{selected.title} · {submission.round_name}</span>
            <h2>{teamName}</h2>
            <p>Team ID · {submission.registration?.team?.id ? teamIdentifier(submission.registration.team.id) : 'Individual'} · Team lead · {teamLead?.full_name || 'Not available'} · Submitted {dateLabel(submission.submitted_at)}</p>
          </header>
          <nav className="lead-submission-tabs" aria-label="Submission details">
            <button type="button" className={submissionReviewTab === 'submission' ? 'active' : ''} onClick={() => setSubmissionReviewTab('submission')}>Team submission</button>
            <button type="button" className={submissionReviewTab === 'evaluation' ? 'active' : ''} onClick={() => setSubmissionReviewTab('evaluation')}>Evaluation</button>
          </nav>
          {submissionReviewTab === 'submission' ? (
            <div className="lead-submission-content">
              {fields.map((field) => {
                const files = (submission.files || []).filter((file) => file.field_key === field.key)
                const value = values[field.key] || (field.key === 'project_description' ? submission.project_description : field.key === 'project_link' ? submission.submission_url : field.key === 'submission_notes' ? submission.submission_notes : '')
                return (
                  <article className="lead-submission-answer" key={field.key}>
                    <h3>{field.label}</h3>
                    {field.type === 'file' ? (
                      files.length ? <div className="lead-submission-files">{files.map((file) => <a key={file.id} href={file.download_url} target="_blank" rel="noreferrer"><ArrowUpRight size={16} />{file.name}</a>)}</div> : <p>No file uploaded.</p>
                    ) : field.type === 'url' && value ? (
                      <a className="lead-submission-url" href={value} target="_blank" rel="noreferrer">{value}<ArrowUpRight size={16} /></a>
                    ) : <p>{value || 'Not provided.'}</p>}
                  </article>
                )
              })}
              {(submission.files || []).filter((file) => !fields.some((field) => field.key === file.field_key)).length > 0 && (
                <article className="lead-submission-answer"><h3>Attached files</h3><div className="lead-submission-files">
                  {(submission.files || []).filter((file) => !fields.some((field) => field.key === file.field_key)).map((file) => <a key={file.id} href={file.download_url} target="_blank" rel="noreferrer"><ArrowUpRight size={16} />{file.name}</a>)}
                </div></article>
              )}
              {!fields.length && <p className="lead-submission-empty">No submission fields were configured for this round.</p>}
            </div>
          ) : (
            <div className="lead-submission-evaluation">
              {!!round?.evaluation_criteria?.length && (
                <div className="portal-rubric-grid">
                  {round.evaluation_criteria.map((criterion) => (
                    <label key={criterion.name}>{criterion.name} · max {criterion.max_score}
                      <input type="number" min="0" max={criterion.max_score} value={scoreBreakdown[criterion.name] ?? ''} onChange={(event) => {
                        const next = { ...scoreBreakdown }
                        if (event.target.value === '') delete next[criterion.name]
                        else next[criterion.name] = Number(event.target.value)
                        setEvaluationDraft((current) => ({ ...current, [submission.id]: { ...current[submission.id], score_breakdown: next, evaluation_score: Object.values(next).reduce((sum, score) => sum + Number(score || 0), 0) } }))
                      }} />
                    </label>
                  ))}
                  <span className="portal-inline-meta">Total: {scoreTotal} / {round.evaluation_criteria.reduce((sum, criterion) => sum + criterion.max_score, 0)}</span>
                </div>
              )}
              <label className="portal-review-field">Evaluator feedback
                <textarea rows={4} value={draft.evaluation_notes ?? submission.evaluation_notes ?? ''} onChange={(event) => setEvaluationDraft((current) => ({ ...current, [submission.id]: { ...current[submission.id], evaluation_notes: event.target.value } }))} />
              </label>
              <label className="portal-review-field">Evaluation status
                <select value={draft.evaluation_status || submission.evaluation_status || 'pending'} onChange={(event) => setEvaluationDraft((current) => ({ ...current, [submission.id]: { ...current[submission.id], evaluation_status: event.target.value } }))}>
                  {['pending', 'under_review', 'reviewed', 'accepted', 'rejected', 'needs_changes', 'resubmission_required'].map((status) => <option key={status} value={status}>{status.replaceAll('_', ' ')}</option>)}
                </select>
              </label>
              <label className="lead-resubmission-option">
                <input type="checkbox" checked={Boolean(draft.is_resubmission_enabled ?? submission.is_resubmission_enabled)} onChange={(event) => setEvaluationDraft((current) => ({ ...current, [submission.id]: { ...current[submission.id], is_resubmission_enabled: event.target.checked } }))} />
                <span><strong>Allow resubmission after deadline</strong><small>Let this team update its submission after the deadline.</small></span>
              </label>
              <button type="button" className="portal-primary-button" disabled={busy} onClick={() => saveEvaluation(submission)}>Save evaluation</button>
            </div>
          )}
        </div>
      )
    }

    if (selectedLeadRound) {
      const round = selected?.rounds?.find((entry, index) => entry.name === selectedLeadRound.name && index === selectedLeadRound.index)
      const entries = submissions.filter((submission) => submission.round_name === selectedLeadRound.name)
      return (
        <div className="lead-review-round-page">
          <button type="button" className="lead-submission-back" onClick={() => setSelectedLeadRound(null)}><ArrowLeft size={17} /> All rounds</button>
          <header className="lead-review-round-page-heading">
            <span className="portal-kicker">{selected.title}</span>
            <div><span className="lead-round-number">Round {selectedLeadRound.index + 1}</span><h2>{selectedLeadRound.name}</h2></div>
            <p>{entries.length} team{entries.length === 1 ? '' : 's'} submitted this round.</p>
          </header>
          {entries.length ? (
            <div className="lead-round-review-list">
              {entries.map((submission) => {
                const teamName = submission.registration?.team?.name || submission.registration?.team_name || 'Individual participant'
                const teamId = submission.registration?.team?.id
                const teamLead = submission.registration?.team?.leader?.full_name || submission.registration?.user?.full_name
                const evaluated = submission.evaluation_score != null || submission.evaluation_status === 'reviewed' || submission.evaluation_status === 'accepted'
                return (
                  <button type="button" className="lead-round-team-card" key={submission.id} onClick={() => { setSelectedLeadSubmission(submission); setSubmissionReviewTab('submission') }}>
                    <span className="lead-round-team-card-top"><strong>{teamName}</strong><span className={`portal-status-badge ${evaluated ? 'status-reviewed' : 'status-pending'}`}>{evaluated ? 'Evaluated' : 'Needs evaluation'}</span></span>
                    <span className="lead-round-team-id">{teamId ? teamIdentifier(teamId) : 'Individual participant'}</span>
                    <span className="lead-round-team-lead">Team lead · {teamLead || 'Not available'}</span>
                    <span className="lead-round-team-time">Submitted {dateLabel(submission.submitted_at)}</span>
                    <span className="lead-round-entry-open">View submission & evaluate <ArrowUpRight size={15} /></span>
                  </button>
                )
              })}
            </div>
          ) : <div className="portal-empty"><strong>No submissions for this round</strong><p>Submitted teams will appear here.</p></div>}
        </div>
      )
    }

    return (
      <div className="hackathon-workspace-panel">
        <div className="hackathon-workspace-heading"><div><span className="portal-kicker">ROUND MANAGEMENT</span><h3>{selected?.title}</h3></div></div>
        <section className="lead-round-publish-panel">
          <div>
            <strong>{selected?.results_published ? 'Results published' : `Evaluated submissions · ${evaluatedCount} of ${submissions.length}`}</strong>
            <span>{selected?.results_published ? 'Published scores are now visible to students.' : 'Publish results after every submitted team across all rounds has a saved score.'}</span>
          </div>
          <button
            type="button"
            className="portal-primary-button"
            disabled={busy || selected?.results_published || !allEvaluated}
            onClick={() => {
              if (window.confirm(`Publish evaluated results for ${selected.title}? Students will be able to see their scores and feedback.`)) {
                act(() => portalApi(`/api/hackathons/${selected.id}/`, {
                  method: 'PATCH',
                  body: JSON.stringify({ results_published: true }),
                }), 'All evaluated results published to students.')
              }
            }}
          >
            {selected?.results_published ? 'Results published' : 'Publish all results'}
          </button>
        </section>
        {selected?.rounds?.length ? (
          <div className="lead-hackathon-review-rounds">
            {selected.rounds.map((round, index) => {
              const entries = submissions.filter((submission) => submission.round_name === round.name)
              return (
                <article className="lead-review-round-tile" key={round.name}>
                  <span className="lead-round-number">Round {index + 1}</span>
                  <strong>{round.name}</strong>
                  <span>{entries.length} submission{entries.length === 1 ? '' : 's'}</span>
                  <small>Deadline · {dateLabel(round.submission_deadline || round.ends_at)}</small>
                  <button type="button" className="portal-secondary-button lead-review-round-open" onClick={() => setSelectedLeadRound({ name: round.name, index })}>View submissions <ArrowUpRight size={15} /></button>
                </article>
              )
            })}
          </div>
        ) : <div className="portal-empty"><strong>No rounds configured</strong><p>Edit this hackathon to add rounds and submission fields.</p></div>}
      </div>
    )
  }

  const renderProblems = () => (
    <div className="hackathon-workspace-panel">
      <div className="hackathon-workspace-heading"><div><span className="portal-kicker">CHALLENGE BRIEFS</span><h3>Problem statements</h3></div><select className="hackathon-filter" value={selectedId || ''} onChange={(event) => setSelectedId(event.target.value)}>{hackathons.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></div>
      {isLead && selected && <form className="hackathon-problem-form" onSubmit={createProblem}>
        <strong><Plus size={16} /> {editingProblemId ? 'Edit problem statement' : 'Add a problem statement'}</strong>
        <div className="hackathon-form-grid">
          <label>Title<input required maxLength={180} value={problemDraft.title} onChange={(event) => setProblemDraft({ ...problemDraft, title: event.target.value })} /></label>
          <label>Domain<select required disabled={selected.domain_selection_mode === 'single'} value={selected.domain_selection_mode === 'single' ? String(selected.domains?.[0]?.id || '') : problemDraft.domain_id} onChange={(event) => setProblemDraft({ ...problemDraft, domain_id: event.target.value })}><option value="">Choose a domain</option>{(selected.domains || []).map((domain) => <option key={domain.id} value={domain.id}>{domain.name}</option>)}</select></label>
          <label>Category<input maxLength={100} value={problemDraft.category} onChange={(event) => setProblemDraft({ ...problemDraft, category: event.target.value })} /></label>
          <label>Difficulty<select value={problemDraft.difficulty} onChange={(event) => setProblemDraft({ ...problemDraft, difficulty: event.target.value })}><option value="beginner">Easy</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select></label>
          <label className="hackathon-form-wide">Description<textarea required rows={3} value={problemDraft.description} onChange={(event) => setProblemDraft({ ...problemDraft, description: event.target.value })} /></label>
          <label>Constraints<textarea rows={2} value={problemDraft.constraints} onChange={(event) => setProblemDraft({ ...problemDraft, constraints: event.target.value })} /></label>
          <label>Expected deliverables<textarea rows={2} value={problemDraft.deliverables} onChange={(event) => setProblemDraft({ ...problemDraft, deliverables: event.target.value })} /></label>
          <label className="hackathon-form-wide">Submission requirements<textarea rows={2} value={problemDraft.submission_requirements} onChange={(event) => setProblemDraft({ ...problemDraft, submission_requirements: event.target.value })} /></label>
          <label>Reference file (up to 10 MB)<input type="file" onChange={(event) => setProblemFile(event.target.files?.[0] || null)} /></label>
        </div>
        <div className="hackathon-round-actions"><button className="portal-primary-button" disabled={busy}>{editingProblemId ? 'Save changes' : 'Save as draft'}</button>{editingProblemId && <button type="button" className="portal-secondary-button" onClick={() => { setEditingProblemId(null); setProblemDraft(emptyProblemDraft); setProblemFile(null) }}>Cancel edit</button>}</div>
      </form>}
      {!isLead && revealIsFuture && <ProblemStatementCountdown revealAt={selected.problem_statement_reveal_at} onUnlock={loadWorkspace} />}
      {!isLead && !revealIsFuture && !currentTeam && <div className="portal-empty"><strong>Join or create a team first</strong><p>Your team’s selected domain determines which problem statements are available.</p></div>}
      {studentProblems.length ? <div className="hackathon-problem-list">{studentProblems.map((problem) => {
        const selectedByTeam = currentTeam?.selected_problem_statement?.id === problem.id
        const canSelect = !isLead && currentTeam && currentTeam.leader.id === user?.id && !revealIsFuture
        return <article className={`hackathon-problem-card${selectedByTeam ? ' selected' : ''}`} key={problem.id}>
          <div><span className="portal-kicker">{problem.domain?.name || problem.category || 'Problem statement'}</span><h4>{problem.title}</h4></div>
          <span className={`portal-status-badge ${problem.is_published ? 'status-accepted' : 'status-pending'}`}>{isLead ? (problem.is_published ? 'Published' : 'Draft') : problem.difficulty}</span>
          <p>{problem.description}</p>
          {problem.constraints && <p><strong>Constraints:</strong> {problem.constraints}</p>}{problem.deliverables && <p><strong>Deliverables:</strong> {problem.deliverables}</p>}{problem.submission_requirements && <p><strong>Submission requirements:</strong> {problem.submission_requirements}</p>}
          {problem.reference_download && <a className="portal-secondary-button" href={problem.reference_download.download_url}>{problem.reference_download.name}</a>}
          {isLead ? <div className="hackathon-round-actions"><button className="portal-secondary-button" type="button" onClick={() => editProblem(problem)}>Edit</button><button className="portal-secondary-button" type="button" onClick={() => { if (window.confirm(`Delete “${problem.title}”?`)) act(() => portalApi(`/api/problem-statements/${problem.id}/`, { method: 'DELETE' }), 'Problem statement deleted.') }}>Delete</button><button className="portal-secondary-button" type="button" onClick={() => act(() => portalApi(`/api/problem-statements/${problem.id}/`, { method: 'PATCH', body: JSON.stringify({ is_published: !problem.is_published }) }), problem.is_published ? 'Problem statement unpublished.' : 'Problem statement published.')}>{problem.is_published ? 'Unpublish' : 'Publish for students'}</button></div> : currentTeam && <button className={selectedByTeam ? 'portal-secondary-button' : 'portal-primary-button'} disabled={!canSelect || busy || selectedByTeam} onClick={() => act(() => portalApi(`/api/teams/${currentTeam.id}/problem-statement/`, { method: 'POST', body: JSON.stringify({ problem_statement_id: problem.id }) }), 'Problem statement selected for your team.')}>{selectedByTeam ? 'Selected for your team' : canSelect ? 'Select for team' : 'Team leader selects'}</button>}
        </article>
      })}</div> : !revealIsFuture && (isLead ? <div className="portal-empty"><strong>No problem statements yet</strong><p>Add a challenge brief, save it as a draft, and publish it when it is ready.</p></div> : currentTeam && <div className="portal-empty"><strong>No published statements for this domain</strong><p>Published challenge briefs for {currentTeam.selected_domain?.name || 'your team’s domain'} will appear here after the reveal.</p></div>)}
    </div>
  )

  const renderLeaderboard = () => (
    <div className="hackathon-workspace-panel"><div className="hackathon-workspace-heading"><div><span className="portal-kicker">PUBLISHED RESULTS</span><h3>Leaderboard</h3></div><select className="hackathon-filter" value={selectedId || ''} onChange={(event) => setSelectedId(event.target.value)}>{hackathons.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></div>
      {!selected?.results_published ? <div className="portal-empty"><Flag size={20} /><strong>Results are not published yet</strong><p>Scores and ranks appear here after an SLTC lead publishes the results.</p></div> : leaderboard?.results?.length ? <div className="hackathon-leaderboard"><div className="hackathon-leaderboard-row header"><span>Rank</span><span>Team</span><span>Round scores</span><span>Total</span></div>{leaderboard.results.map((row) => <div className="hackathon-leaderboard-row" key={`${row.rank}-${row.team_name}`}><strong>#{row.rank}</strong><strong>{row.team_name}</strong><span>{Object.entries(row.round_scores).map(([round, score]) => `${round}: ${score}`).join(' · ') || 'Awaiting evaluation'}</span><strong>{row.total_score}</strong></div>)}</div> : <div className="portal-empty"><strong>No scored submissions yet</strong><p>The published results are available, but no scores have been entered.</p></div>}
    </div>
  )

  const renderCertificates = () => (
    <div className="hackathon-workspace-panel"><div className="hackathon-workspace-heading"><div><span className="portal-kicker">ACHIEVEMENTS</span><h3>Certificates</h3></div><select className="hackathon-filter" value={selectedId || ''} onChange={(event) => setSelectedId(event.target.value)}>{hackathons.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select></div>
      {isLead && selected
        ? <EventCertificateWorkspace hackathon={selected} isLead />
        : certificates.length ? <div className="hackathon-certificate-list">{certificates.map((certificate) => <article key={certificate.certificate_id}><FileText size={19} /><div><strong>{certificate.category}</strong><span>{certificate.hackathon} · {certificate.team_name || 'Individual participant'}</span><small>{certificate.certificate_id}</small></div><a href={certificate.download_url || `/api/certificates/${certificate.id}/download/`} className="portal-secondary-button"><Download size={14} /> PDF</a></article>)}</div> : <div className="portal-empty"><strong>No certificates issued</strong><p>Published certificates for this event appear here and in My Certificates.</p></div>}
    </div>
  )

  const feedbackQuestionTypes = [
    ['short_answer', 'Short answer'],
    ['long_answer', 'Long answer'],
    ['single_choice', 'Single choice'],
    ['multiple_choice', 'Multiple choice'],
    ['rating', '1–5 rating'],
    ['yes_no', 'Yes / No'],
    ['emoji_rating', 'Emoji rating'],
  ]
  const renderFeedback = () => {
    if (!selected) {
      return <div className="portal-empty"><strong>Select a hackathon</strong><p>Feedback is managed separately for each event.</p></div>
    }

    if (isLead) {
      const form = feedbackForm
      const choiceTypes = ['single_choice', 'multiple_choice']
      const savePayload = form ? {
        title: form.title,
        welcome_message: form.welcome_message,
        questions: (form.questions || []).map((question) => ({
          ...(question.id ? { id: question.id } : {}),
          text: question.text,
          answer_type: question.answer_type,
          options: choiceTypes.includes(question.answer_type) ? feedbackOptions(question) : [],
          is_required: Boolean(question.is_required),
        })),
      } : null
      const saveForm = async () => {
        await portalApi(`/api/hackathons/${selected.id}/feedback/`, {
          method: 'PATCH',
          body: JSON.stringify(savePayload),
        })
      }
      const formatAnswer = (answer) => {
        if (answer == null || answer === '') return 'No answer'
        if (typeof answer === 'boolean') return answer ? 'Yes' : 'No'
        return Array.isArray(answer) ? answer.join(', ') : String(answer)
      }
      return <div className="hackathon-workspace-panel">
        <div className="hackathon-workspace-heading">
          <div><span className="portal-kicker">EVENT FEEDBACK</span><h3>{selected.title}</h3></div>
          <select className="hackathon-filter" value={selectedId || ''} onChange={(event) => setSelectedId(event.target.value)} aria-label="Select hackathon feedback">
            {hackathons.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </div>
        {feedbackLoading && <p className="portal-loading-inline">Loading feedback form and responses...</p>}
        {!feedbackLoading && !form && <section className="hackathon-feedback-create">
          <h4>Create this event’s feedback form</h4>
          <p>Start with eight suggested questions, then customize and publish them for registered students.</p>
          <button type="button" className="portal-primary-button" disabled={busy} onClick={() => feedbackAction(
            () => portalApi(`/api/hackathons/${selected.id}/feedback/`, { method: 'POST', body: JSON.stringify({}) }),
            'Default feedback form created.',
          )}>Create default form</button>
        </section>}
        {form && <>
          <div className="hackathon-feedback-stats">
            <article><span>Confirmed participants</span><strong>{feedbackStats?.total_registrations || 0}</strong></article>
            <article><span>Responses received</span><strong>{feedbackStats?.submitted_count || 0}</strong></article>
            <article><span>Pending responses</span><strong>{feedbackStats?.pending_count || 0}</strong></article>
            <article><span>Response rate</span><strong>{feedbackStats?.response_rate || 0}%</strong></article>
          </div>
          {feedbackStats?.analytics?.length > 0 && <section className="hackathon-feedback-analytics">
            <div><span className="portal-kicker">RESPONSE INSIGHTS</span><h4>Feedback analytics</h4></div>
            <div className="hackathon-feedback-analytics-grid">{feedbackStats.analytics.map((item, index) => {
              const maxCount = Math.max(1, ...item.distribution.map((entry) => entry.count))
              return <article key={`${item.question}-${index}`}>
                <strong>{item.question}</strong>
                <span>{item.responses} response{item.responses === 1 ? '' : 's'}{item.average_rating != null ? ` · Average rating ${item.average_rating}/5` : ''}</span>
                {item.distribution.length > 0 && <div className="hackathon-feedback-distribution">{item.distribution.map((entry) => <div key={entry.label}>
                  <span>{entry.label}</span><div><i style={{ width: `${(entry.count / maxCount) * 100}%` }} /></div><b>{entry.count}</b>
                </div>)}</div>}
              </article>
            })}</div>
          </section>}
          <section className="hackathon-feedback-builder">
            <div className="hackathon-feedback-builder-heading">
              <div><span className={`hackathon-feedback-status ${form.status}`}>{form.status}</span><h4>Form builder</h4></div>
              <div className="hackathon-feedback-actions">
                <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => feedbackAction(saveForm, 'Feedback form saved.')}>Save changes</button>
                {form.status === 'published'
                  ? <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => feedbackAction(() => portalApi(`/api/hackathons/${selected.id}/feedback/close/`, { method: 'POST', body: JSON.stringify({}) }), 'Feedback form closed.')}>Close form</button>
                  : <button type="button" className="portal-primary-button" disabled={busy} onClick={() => feedbackAction(async () => {
                    await saveForm()
                    await portalApi(`/api/hackathons/${selected.id}/feedback/publish/`, { method: 'POST', body: JSON.stringify({}) })
                  }, form.status === 'closed' ? 'Feedback form reopened.' : 'Feedback form published.')}>{form.status === 'closed' ? 'Reopen form' : 'Publish form'}</button>}
              </div>
            </div>
            <label className="hackathon-feedback-field">Form title
              <input value={form.title} maxLength={180} onChange={(event) => setFeedbackForm({ ...form, title: event.target.value })} />
            </label>
            <label className="hackathon-feedback-field">Welcome message
              <textarea rows="2" maxLength={500} value={form.welcome_message} onChange={(event) => setFeedbackForm({ ...form, welcome_message: event.target.value })} />
            </label>
            <div className="hackathon-feedback-question-list">
              {(form.questions || []).map((question, index) => <article className="hackathon-feedback-question" key={question.id || `new-${index}`}>
                <div className="hackathon-feedback-question-top">
                  <strong>Question {index + 1}</strong>
                  <div className="hackathon-feedback-question-actions">
                    <button type="button" className="portal-secondary-button" disabled={index === 0} onClick={() => setFeedbackForm({
                      ...form,
                      questions: form.questions.map((item, itemIndex, list) => {
                        if (itemIndex === index - 1) return list[index]
                        if (itemIndex === index) return list[index - 1]
                        return item
                      }),
                    })}>Move up</button>
                    <button type="button" className="portal-secondary-button" disabled={index === form.questions.length - 1} onClick={() => setFeedbackForm({
                      ...form,
                      questions: form.questions.map((item, itemIndex, list) => {
                        if (itemIndex === index + 1) return list[index]
                        if (itemIndex === index) return list[index + 1]
                        return item
                      }),
                    })}>Move down</button>
                    <button type="button" className="portal-secondary-button" onClick={() => setFeedbackForm({
                      ...form,
                      questions: form.questions.filter((_, itemIndex) => itemIndex !== index),
                    })}>Remove</button>
                  </div>
                </div>
                <label className="hackathon-feedback-field">Question
                  <input value={question.text} maxLength={500} onChange={(event) => setFeedbackForm({
                    ...form,
                    questions: form.questions.map((item, itemIndex) => itemIndex === index ? { ...item, text: event.target.value } : item),
                  })} />
                </label>
                <div className="hackathon-feedback-question-config">
                  <label className="hackathon-feedback-field">Answer type
                    <select value={question.answer_type} onChange={(event) => setFeedbackForm({
                      ...form,
                      questions: form.questions.map((item, itemIndex) => itemIndex === index ? { ...item, answer_type: event.target.value, options: [] } : item),
                    })}>
                      {feedbackQuestionTypes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                  </label>
                  {choiceTypes.includes(question.answer_type) && <label className="hackathon-feedback-field">Options (one per line)
                    <textarea rows="3" value={feedbackOptions(question).join('\n')} onChange={(event) => setFeedbackForm({
                      ...form,
                      questions: form.questions.map((item, itemIndex) => itemIndex === index ? {
                        ...item,
                        options: event.target.value.split('\n').map((option) => option.trim()).filter(Boolean),
                      } : item),
                    })} />
                  </label>}
                  <label className="hackathon-feedback-required"><input type="checkbox" checked={Boolean(question.is_required)} onChange={(event) => setFeedbackForm({
                    ...form,
                    questions: form.questions.map((item, itemIndex) => itemIndex === index ? { ...item, is_required: event.target.checked } : item),
                  })} /> Required question</label>
                </div>
              </article>)}
            </div>
            <button type="button" className="portal-secondary-button" disabled={form.questions.length >= 50} onClick={() => setFeedbackForm({
              ...form,
              questions: [...form.questions, {
                text: '',
                answer_type: 'short_answer',
                options: [],
                is_required: false,
              }],
            })}><Plus size={15} /> Add question</button>
          </section>
          <section className="hackathon-feedback-responses">
            <div className="hackathon-workspace-heading"><div><span className="portal-kicker">STUDENT RESPONSES</span><h4>Responses and status</h4></div></div>
            <div className="hackathon-feedback-filters">
              <input type="search" value={feedbackSearch} onChange={(event) => setFeedbackSearch(event.target.value)} placeholder="Search name or roll number" aria-label="Search feedback responses" />
              <select value={feedbackResponseStatus} onChange={(event) => setFeedbackResponseStatus(event.target.value)} aria-label="Filter response status">
                <option value="all">All students</option><option value="submitted">Submitted</option><option value="pending">Pending</option>
              </select>
              <select value={feedbackTeamFilter} onChange={(event) => setFeedbackTeamFilter(event.target.value)} aria-label="Filter feedback by team">
                <option value="">All teams</option>{feedbackStats?.teams?.map((team) => <option key={team} value={team}>{team}</option>)}
              </select>
              <select value={feedbackOrdering} onChange={(event) => setFeedbackOrdering(event.target.value)} aria-label="Sort feedback responses">
                <option value="-submitted_at">Newest submissions</option><option value="submitted_at">Oldest submissions</option>
              </select>
            </div>
            {feedbackStats?.results?.length ? <div className="hackathon-feedback-table-wrap"><table className="hackathon-feedback-table">
              <thead><tr><th>Student</th><th>Roll number</th><th>Team</th><th>Status</th><th>Submitted</th><th>Response</th></tr></thead>
              <tbody>{feedbackStats.results.map((row) => <tr key={row.student_id}>
                <td>{row.student_name}</td><td>{row.roll_number}</td><td>{row.team_name || 'Individual'}</td>
                <td><span className={`hackathon-feedback-status ${row.status}`}>{row.status}</span></td>
                <td>{row.submitted_at ? dateLabel(row.submitted_at) : '—'}</td>
                <td><button type="button" className="portal-secondary-button" disabled={!row.response_id} onClick={async () => {
                  try {
                    setFeedbackDetail(await portalApi(`/api/hackathons/${selected.id}/feedback/responses/${row.response_id}/`))
                  } catch (detailError) {
                    setError(detailError.message || 'Unable to open this response.')
                  }
                }}>View feedback</button></td>
              </tr>)}</tbody>
            </table></div> : <div className="portal-empty"><strong>No matching feedback records</strong><p>Confirmed hackathon registrations appear here, including students who have not submitted yet.</p></div>}
          </section>
          {feedbackDetail && <div className="hackathon-team-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setFeedbackDetail(null) }}>
            <section className="hackathon-team-modal hackathon-feedback-response-modal" role="dialog" aria-modal="true" aria-label="Student feedback response">
              <button type="button" className="hackathon-team-modal-close" onClick={() => setFeedbackDetail(null)} aria-label="Close feedback response">×</button>
              <span className="portal-kicker">STUDENT FEEDBACK</span><h2>{feedbackDetail.student_name}</h2>
              <p>{feedbackDetail.roll_number} · {feedbackDetail.team_name || 'Individual participant'} · {dateLabel(feedbackDetail.submitted_at)}</p>
              <div className="hackathon-feedback-answer-list">{feedbackDetail.answers.map((answer, index) => <article key={`${answer.question_text}-${index}`}>
                <strong>{answer.question_text}</strong><p>{formatAnswer(answer.value)}</p>
              </article>)}</div>
            </section>
          </div>}
        </>}
      </div>
    }

    if (feedbackLoading) return <div className="portal-loading-inline">Loading this hackathon’s feedback form...</div>
    if (feedbackResponse?.status === 'not_registered') {
      return <div className="portal-empty"><strong>Feedback is for registered participants</strong><p>Complete a confirmed registration for {selected.title} to submit feedback.</p></div>
    }
    if (!feedbackResponse?.available) {
      return <div className="portal-empty"><strong>{feedbackResponse?.status === 'closed' ? 'Feedback is closed' : 'Feedback is not available yet'}</strong><p>The lead has not opened a feedback form for {selected.title}.</p></div>
    }
    if (feedbackResponse.submitted) {
      return <div className="hackathon-feedback-thank-you"><Check size={26} /><h3>Thank you for your feedback</h3><p>Your response was submitted on {dateLabel(feedbackResponse.submitted_at)}. Each participant can submit once.</p></div>
    }
    const questions = feedbackForm?.questions || []
    const setAnswer = (questionId, value) => setFeedbackDraft((current) => ({ ...current, [questionId]: value }))
    const renderAnswerField = (question) => {
      const value = feedbackDraft[question.id]
      if (question.answer_type === 'short_answer') return <input type="text" maxLength={500} required={question.is_required} value={value || ''} onChange={(event) => setAnswer(question.id, event.target.value)} />
      if (question.answer_type === 'long_answer') return <textarea rows="4" maxLength={5000} required={question.is_required} value={value || ''} onChange={(event) => setAnswer(question.id, event.target.value)} />
      if (question.answer_type === 'single_choice') return <div className="hackathon-feedback-options">{feedbackOptions(question).map((option) => <label key={option}><input type="radio" name={`feedback-${question.id}`} required={question.is_required} checked={value === option} onChange={() => setAnswer(question.id, option)} />{option}</label>)}</div>
      if (question.answer_type === 'multiple_choice') return <div className="hackathon-feedback-options">{feedbackOptions(question).map((option) => {
        const selectedOptions = Array.isArray(value) ? value : []
        return <label key={option}><input type="checkbox" checked={selectedOptions.includes(option)} onChange={(event) => setAnswer(question.id, event.target.checked ? [...selectedOptions, option] : selectedOptions.filter((item) => item !== option))} />{option}</label>
      })}</div>
      if (question.answer_type === 'rating') return <div className="hackathon-feedback-options hackathon-feedback-rating">{[1, 2, 3, 4, 5].map((rating) => <label key={rating}><input type="radio" name={`feedback-${question.id}`} required={question.is_required} checked={value === rating} onChange={() => setAnswer(question.id, rating)} />{rating}</label>)}</div>
      if (question.answer_type === 'yes_no') return <div className="hackathon-feedback-options">{[['yes', true], ['no', false]].map(([label, choice]) => <label key={label}><input type="radio" name={`feedback-${question.id}`} required={question.is_required} checked={value === choice} onChange={() => setAnswer(question.id, choice)} />{label === 'yes' ? 'Yes' : 'No'}</label>)}</div>
      return <div className="hackathon-feedback-options hackathon-feedback-emojis">{['😡', '😕', '😐', '😊', '🤩'].map((emoji) => <label key={emoji}><input type="radio" name={`feedback-${question.id}`} required={question.is_required} checked={value === emoji} onChange={() => setAnswer(question.id, emoji)} /><span>{emoji}</span></label>)}</div>
    }
    return <div className="hackathon-workspace-panel">
      <div className="hackathon-workspace-heading"><div><span className="portal-kicker">HACKATHON FEEDBACK</span><h3>{feedbackForm?.title || selected.title}</h3></div>
        <select className="hackathon-filter" value={selectedId || ''} onChange={(event) => setSelectedId(event.target.value)} aria-label="Select registered hackathon">
          {hackathons.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
      </div>
      <form className="hackathon-student-feedback-form" onSubmit={(event) => {
        event.preventDefault()
        feedbackAction(() => portalApi(`/api/hackathons/${selected.id}/feedback/respond/`, {
          method: 'POST',
          body: JSON.stringify({
            answers: questions.map((question) => ({
              question_id: question.id,
              value: feedbackDraft[question.id] ?? (question.answer_type === 'multiple_choice' ? [] : null),
            })),
          }),
        }), 'Your feedback has been submitted.')
      }}>
        <p>{feedbackForm?.welcome_message}</p>
        {questions.map((question, index) => <fieldset className="hackathon-student-feedback-question" key={question.id}>
          <legend>{index + 1}. {question.text}{question.is_required && <span aria-label="required"> *</span>}</legend>
          {renderAnswerField(question)}
        </fieldset>)}
        <button type="submit" className="portal-primary-button" disabled={busy}>Submit feedback</button>
        <small>You can submit one response for this hackathon.</small>
      </form>
    </div>
  }

  const renderNotifications = () => (
    <div className="hackathon-workspace-panel"><div className="hackathon-workspace-heading"><div><span className="portal-kicker">UPDATES</span><h3>Hackathon notifications</h3></div></div>
      {notifications.length ? <div className="hackathon-notification-list">{notifications.map((notification) => <article className={notification.is_read ? 'read' : ''} key={notification.id}><Bell size={17} /><div><strong>{notification.title}</strong><p>{notification.message}</p><small>{dateLabel(notification.created_at)}</small></div>{!notification.is_read && <button className="portal-secondary-button" onClick={() => act(() => portalApi(`/api/hackathon-notifications/${notification.id}/read/`, { method: 'POST', body: JSON.stringify({}) }), 'Notification marked as read.')}>Mark read</button>}</article>)}</div> : <div className="portal-empty"><strong>You’re all caught up</strong><p>Registration, review, results, and certificate updates will show here.</p></div>}
    </div>
  )

  const renderPayments = () => (
    <div className="hackathon-workspace-panel">
      <div className="hackathon-workspace-heading"><div><span className="portal-kicker">PAYMENT MANAGEMENT</span><h3>Registration payments</h3></div></div>
      <div className="hackathon-payment-totals"><article><span>Verified collections</span><strong>₹{((leadPayments.summary.successful_amount_paise || 0) / 100).toFixed(2)}</strong></article><article><span>Pending</span><strong>{leadPayments.summary.pending_count || 0}</strong></article><article><span>Failed</span><strong>{leadPayments.summary.failed_count || 0}</strong></article></div>
      <div className="hackathon-payment-filters"><select className="hackathon-filter" value={paymentHackathonFilter} onChange={(event) => { setPaymentHackathonFilter(event.target.value); setPaymentTeamFilter('') }} aria-label="Filter payments by hackathon"><option value="">All hackathons</option>{hackathons.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}</select><select className="hackathon-filter" value={paymentTeamFilter} onChange={(event) => setPaymentTeamFilter(event.target.value)} aria-label="Filter payments by team"><option value="">All teams</option>{leadPayments.teams?.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}</select><select className="hackathon-filter" value={paymentStatusFilter} onChange={(event) => setPaymentStatusFilter(event.target.value)} aria-label="Filter payments by status"><option value="">All payment statuses</option>{['awaiting_payment', 'pending', 'processing', 'successful', 'failed', 'cancelled', 'refunded'].map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select></div>
      {leadPayments.results.length ? <div className="hackathon-lead-payment-list">{leadPayments.results.map((payment) => {
        const orderRecoveryNeeded = payment.status === 'processing' && !payment.razorpay_order_id
        const displayedStatus = orderRecoveryNeeded ? 'Order recovery needed' : payment.status
        return <article className="hackathon-lead-payment-card" key={payment.id}><div className="hackathon-payment-panel-heading"><div><span className="portal-kicker">{payment.hackathon_name}</span><strong>{payment.team_name}</strong></div><span className={`portal-status-badge ${orderRecoveryNeeded ? 'status-recovery-needed' : `status-${payment.status}`}`}>{displayedStatus}</span></div>{orderRecoveryNeeded && <p className="hackathon-payment-recovery-note">No Razorpay order ID was saved. Ask the team leader to select Continue payment to safely recover or recreate the order.</p>}<div className="hackathon-lead-payment-details"><span>Team lead <strong>{payment.team_leader}</strong></span><span>Participants <strong>{payment.participant_count}</strong></span><span>Fee per person <strong>₹{payment.fee_per_person}</strong></span><span>Team amount <strong>₹{(payment.amount_paise / 100).toFixed(2)}</strong></span><span>Reference <strong>{payment.verified_reference || 'Not verified'}</strong></span><span>Created <strong>{dateLabel(payment.created_at)}</strong></span></div>{payment.refunds?.map((refund) => <p key={refund.id} className="hackathon-refund-status">Refund · ₹{(refund.amount_paise / 100).toFixed(2)} · {refund.status}</p>)}{payment.status === 'successful' && <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => refundPayment(payment)}>Issue full refund</button>}</article>
      })}</div> : <div className="portal-empty"><strong>No payment records</strong><p>Paid team registrations appear here after payment orders are created.</p></div>}
    </div>
  )

  return (
    <section className="hackathon-workspace">
      {isLead && !leadDashboardOpen && renderExplore()}
      {isLead && leadDashboardOpen && selected && (
        <>
          <button type="button" className="portal-secondary-button hackathon-management-back" onClick={() => { setLeadDashboardOpen(false); setTeamDetail(null); setTab('overview') }}>
            <ArrowLeft size={16} /> Back to Hackathons
          </button>
          <header className="hackathon-management-header">
            {selected.banner_download
              ? <img className="hackathon-management-banner" src={selected.banner_download} alt={`${selected.title} banner`} />
              : <div className="hackathon-management-banner hackathon-management-banner-placeholder">{selected.theme || selected.title}</div>}
            <div className="hackathon-management-content">
              <div className="hackathon-management-summary">
                <div className="hackathon-management-title">
                  <span className="portal-kicker">HACKATHON MANAGEMENT</span>
                  <h2>{selected.title}</h2>
                  <span className={`portal-status-badge status-${selected.is_published ? eventStatus(selected).toLowerCase() : 'unpublished'}`}>{selected.is_published ? eventStatus(selected) : 'Unpublished'}</span>
                  {(selected.short_description || selected.description) && <p>{selected.short_description || selected.description}</p>}
                </div>
                <div className="hackathon-management-facts">
                  <span><strong>{teams.length}</strong><small>Registered teams</small></span>
                  <span><strong>{selected.domains?.length || 0}</strong><small>Domains</small></span>
                  <span><strong>{selected.rounds?.length || 0}</strong><small>Rounds</small></span>
                </div>
              </div>
              <div className="hackathon-management-meta">
                <span><strong>Event</strong>{dateLabel(selected.starts_at)} — {dateLabel(selected.ends_at)}</span>
                {selected.registration_deadline && <span><strong>Registration closes</strong>{dateLabel(selected.registration_deadline)}</span>}
                {selected.registration_opens_at && <span><strong>Registration opens</strong>{dateLabel(selected.registration_opens_at)}</span>}
              </div>
              <div className="hackathon-management-actions">
                <button type="button" className="portal-secondary-button" onClick={() => onEditHackathon?.(selected)}>Edit Hackathon</button>
                <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => act(() => portalApi(`/api/hackathons/${selected.id}/`, { method: 'PATCH', body: JSON.stringify({ is_published: !selected.is_published }) }), selected.is_published ? 'Hackathon unpublished.' : 'Hackathon published.')}>{selected.is_published ? 'Unpublish' : 'Publish'}</button>
                <button type="button" className="portal-secondary-button hackathon-delete-action" disabled={busy} onClick={() => { if (window.confirm(`Delete "${selected.title}"? This cannot be undone and may remove related records.`)) act(() => portalApi(`/api/hackathons/${selected.id}/`, { method: 'DELETE' }), 'Hackathon deleted.') }}>Delete Hackathon</button>
              </div>
            </div>
          </header>
        </>
      )}
      {(!isLead || leadDashboardOpen) && <nav className="hackathon-workspace-tabs" aria-label="Hackathon modules">{navigation.map(([key, label, Icon]) => <button key={key} className={tab === key ? 'active' : ''} onClick={() => setTab(key)}>{Icon ? <Icon size={15} /> : null}<span>{label}</span>{key === 'notifications' && notifications.some((notification) => !notification.is_read) && <span className="hackathon-unread-count">{notifications.filter((notification) => !notification.is_read).length}</span>}</button>)}</nav>}
      {(error || notice) && <div className={`portal-alert ${error ? 'portal-alert-error' : 'portal-alert-success'}`} role="status"><span>{error || notice}</span><button onClick={() => { setError(''); setNotice('') }} aria-label="Dismiss">×</button></div>}
      {tab === 'explore' && renderExplore()}
      {isLead && leadDashboardOpen && tab === 'overview' && renderOverview()}
      {tab === 'teams' && renderTeams()}
      {tab === 'problems' && renderProblems()}
      {isLead && tab === 'rounds' && renderRounds()}
      {tab === 'leaderboard' && renderLeaderboard()}
      {tab === 'payments' && renderPayments()}
      {tab === 'certificates' && renderCertificates()}
      {tab === 'feedback' && renderFeedback()}
      {tab === 'notifications' && renderNotifications()}
      {teamDetail && (
        <div className="hackathon-team-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setTeamDetail(null) }}>
          <section className="hackathon-team-modal" role="dialog" aria-modal="true" aria-label={`${teamDetail.name} details`}>
            <button type="button" className="hackathon-team-modal-close" onClick={() => setTeamDetail(null)} aria-label="Close team details">×</button>
            <span className="portal-kicker">TEAM DETAILS</span><h2>{teamDetail.name}</h2>
            <div className="hackathon-team-detail-grid">
              <section><h3>Team information</h3><dl><div><dt>Team ID</dt><dd>{teamIdentifier(teamDetail.id)}</dd></div><div><dt>Registered</dt><dd>{dateLabel(teamDetail.created_at)}</dd></div><div><dt>Domain</dt><dd>{teamDetail.selected_domain?.name || teamDetail.selected_domains?.map((domain) => domain.name).join(', ') || 'Not selected'}</dd></div><div><dt>Problem statement</dt><dd>{teamDetail.selected_problem_statement?.title || 'Not selected'}</dd></div></dl></section>
              <section><h3>Team members</h3>{teamDetail.memberships?.map((membership) => <div className="hackathon-team-member-detail" key={membership.id}><strong>{membership.user.full_name}{membership.is_leader ? ' · Team lead' : ''}</strong><span>{membership.user.email}</span></div>)}</section>
              <section><h3>Payment</h3><dl><div><dt>Status</dt><dd>{teamDetail.payment?.status || 'Not prepared'}</dd></div><div><dt>Amount payable</dt><dd>{teamDetail.payment?.amount_paise != null ? `₹${(teamDetail.payment.amount_paise / 100).toFixed(2)}` : 'Not available'}</dd></div><div><dt>Reference</dt><dd>{teamDetail.payment?.verified_reference || teamDetail.payment?.reference || 'Not verified'}</dd></div><div><dt>Paid date</dt><dd>{teamDetail.payment?.successful_at ? dateLabel(teamDetail.payment.successful_at) : 'Not paid'}</dd></div></dl></section>
              <section><h3>Round submissions & evaluation</h3>{teamDetail.submissions?.length ? teamDetail.submissions.map((submission) => <div className="hackathon-team-member-detail" key={submission.id}><strong>{submission.round_name}</strong><span>Status · {submission.status?.replaceAll('_', ' ') || 'Submitted'}</span><small>Submitted · {dateLabel(submission.submitted_at)}</small>{submission.files?.length > 0 && <small>{submission.files.length} uploaded file(s)</small>}<small>Evaluation · {submission.evaluation_status?.replaceAll('_', ' ') || 'Pending'}</small>{submission.evaluation_score != null && <strong>Marks · {submission.evaluation_score}</strong>}<small>{submission.evaluation_notes || 'No evaluator feedback yet.'}</small></div>) : <p>No round submissions yet.</p>}</section>
            </div>
          </section>
        </div>
      )}
    </section>
  )
}

function StudentRounds({ registration, hackathon, user, busy, refresh, report, fail }) {
  const rounds = hackathon.rounds?.length ? hackathon.rounds : [{ name: 'Final submission', starts_at: hackathon.starts_at, ends_at: hackathon.ends_at, submission_deadline: hackathon.ends_at }]
  const isLeader = registration.team?.leader?.id === user?.id || (!registration.team && registration.user?.id === user?.id)
  return <section className="hackathon-round-workspace"><div className="hackathon-workspace-heading"><div><span className="portal-kicker">ROUND SUBMISSIONS</span><h4>Team progress</h4></div></div>
    {rounds.map((round, index) => <RoundEntry key={round.name} registration={registration} hackathon={hackathon} round={round} roundNumber={index + 1} busy={busy} refresh={refresh} report={report} fail={fail} isLeader={isLeader} />)}
  </section>
}

function RoundEntry({ registration, hackathon, round, roundNumber, busy, refresh, report, fail, isLeader }) {
  const submission = registration.submissions.find((item) => item.round_name === round.name)
  const fields = round.submission_fields?.length ? round.submission_fields : [
    { key: 'project_description', label: 'Project description', type: 'text', required: true, max_length: 3000 },
    { key: 'project_link', label: 'GitHub or demo URL', type: 'url', required: false },
    { key: 'submission_notes', label: 'Notes', type: 'text', required: false, max_length: 2000 },
    ...(round.allowed_file_types?.length ? [{ key: 'submission_file', label: 'Supporting file', type: 'file', required: false, allowed_file_types: round.allowed_file_types, max_upload_mb: round.max_upload_mb || 10 }] : []),
  ]
  const [values, setValues] = useState(() => Object.fromEntries(fields.map((field) => [field.key, submission?.submission_data?.[field.key] ?? (field.key === 'project_description' ? submission?.project_description : field.key === 'project_link' ? submission?.submission_url : field.key === 'submission_notes' ? submission?.submission_notes : '')])))
  const [files, setFiles] = useState({})
  const [now, setNow] = useState(Date.now())
  const deadline = round.submission_deadline || round.ends_at
  const startsAt = round.starts_at ? Date.parse(round.starts_at) : null
  const deadlineAt = deadline ? Date.parse(deadline) : null
  const started = !startsAt || startsAt <= now
  const expired = deadlineAt != null && deadlineAt < now
  const open = started && (submission?.is_resubmission_enabled || !expired)
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  useEffect(() => { setValues(Object.fromEntries(fields.map((field) => [field.key, submission?.submission_data?.[field.key] ?? (field.key === 'project_description' ? submission?.project_description : field.key === 'project_link' ? submission?.submission_url : field.key === 'submission_notes' ? submission?.submission_notes : '')]))) }, [submission?.id, submission?.updated_at, round.name])
  async function submit(event) {
    event.preventDefault()
    try {
      const body = new FormData()
      body.append('round_name', round.name)
      body.append('submission_data', JSON.stringify(values))
      fields.filter((field) => field.type === 'file').forEach((field) => (files[field.key] || []).forEach((file) => body.append(`file:${field.key}`, file)))
      await portalApi(`/api/hackathons/${hackathon.id}/submissions/`, { method: 'POST', body })
      report(`${round.name} submission saved.`)
      await refresh()
    } catch (error) { fail(error.message) }
  }
  return <form className="hackathon-round-entry" onSubmit={submit}><div className="hackathon-round-entry-heading"><div className="hackathon-round-title"><span className="hackathon-round-number">Round {roundNumber}</span><strong>{round.name}</strong></div><span className={`portal-status-badge ${submission ? `status-${submission.evaluation_status}` : ''}`}>{submission?.evaluation_status?.replaceAll('_', ' ') || (!started ? 'Locked' : open ? 'Open' : 'Closed')}</span></div>
    {round.submission_instructions && <p>{round.submission_instructions}</p>}<small>Starts · {dateLabel(round.starts_at)} · Deadline · {dateLabel(deadline)}</small>
    {started && <div className="hackathon-round-countdown" aria-live="polite">{expired && submission?.is_resubmission_enabled ? 'Resubmission window open' : expired ? 'Submission closed' : deadlineAt != null ? `Ends in ${countdownLabel(deadlineAt - now)}` : 'Round is open'}</div>}
    {submission && <div className="hackathon-submission-meta">Submitted {dateLabel(submission.submitted_at)}</div>}
    {submission && hackathon.results_published && (submission.evaluation_notes || submission.evaluation_score != null) && <div className="hackathon-submission-results">
      {submission.evaluation_notes && <div className="hackathon-submission-review"><span>Evaluator feedback</span><p>{submission.evaluation_notes}</p></div>}
      {submission.evaluation_score != null && <div className="hackathon-submission-score"><span>Score</span><strong>{submission.evaluation_score}</strong></div>}
    </div>}
    {open && isLeader && <>{fields.map((field) => <label key={field.key}>{field.label}{field.required && ' *'}{field.instructions && <small>{field.instructions}</small>}{field.type === 'file' ? <input type="file" required={field.required && !(submission?.files || []).some((file) => file.field_key === field.key)} multiple={Number(field.max_files || 1) > 1} accept={(field.allowed_file_types || []).join(',')} onChange={(event) => setFiles((current) => ({ ...current, [field.key]: Array.from(event.target.files || []) }))} disabled={busy} /> : field.type === 'url' ? <input type="url" required={field.required} value={values[field.key] || ''} onChange={(event) => setValues((current) => ({ ...current, [field.key]: event.target.value }))} placeholder="https://" /> : <textarea rows={3} required={field.required} maxLength={field.max_length || 3000} value={values[field.key] || ''} onChange={(event) => setValues((current) => ({ ...current, [field.key]: event.target.value }))} />}</label>)}<div className="hackathon-round-actions"><button className="portal-primary-button" disabled={busy}>{submission ? 'Update submission' : 'Submit round'}</button></div></>}
    {open && !isLeader && <p className="portal-inline-meta">The team leader submits and manages this round’s work.</p>}
  </form>
}

function CertificateIssuer({ registrations, busy, issue }) {
  const [registrationId, setRegistrationId] = useState('')
  const [category, setCategory] = useState('Participation')
  return <form className="hackathon-certificate-issuer" onSubmit={(event) => { event.preventDefault(); if (registrationId) issue({ registration_id: Number(registrationId), category }) }}><label>Participant / team<select required value={registrationId} onChange={(event) => setRegistrationId(event.target.value)}><option value="">Select a registered participant</option>{registrations.map((entry) => <option key={entry.id} value={entry.id}>{entry.user.full_name} · {entry.team_name}</option>)}</select></label><label>Achievement<input required maxLength={100} value={category} onChange={(event) => setCategory(event.target.value)} /></label><button className="portal-primary-button" disabled={busy || !registrations.length}>Issue certificate</button></form>
}

function ProblemStatementCountdown({ revealAt, onUnlock }) {
  const [remaining, setRemaining] = useState(Math.max(0, Date.parse(revealAt) - Date.now()))
  const unlockRef = useRef(onUnlock)
  useEffect(() => { unlockRef.current = onUnlock }, [onUnlock])
  useEffect(() => {
    let unlocked = false
    const tick = () => {
      const next = Math.max(0, Date.parse(revealAt) - Date.now())
      setRemaining(next)
      if (!next && !unlocked) {
        unlocked = true
        unlockRef.current?.()
      }
    }
    tick()
    const timer = window.setInterval(tick, 1000)
    return () => window.clearInterval(timer)
  }, [revealAt])
  const totalSeconds = Math.floor(remaining / 1000)
  const days = Math.floor(totalSeconds / 86400)
  const hours = Math.floor((totalSeconds % 86400) / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = totalSeconds % 60
  const clock = [hours, minutes, seconds].map((value) => String(value).padStart(2, '0')).join(' : ')
  return <section className="hackathon-problem-countdown" aria-live="polite"><span className="portal-kicker">PROBLEM STATEMENTS LOCKED</span><h4>Problem Statements Unlock In</h4><strong>{days ? `${days}d · ` : ''}{clock}</strong><p>Get ready! Published problem statements will unlock at the scheduled time.</p></section>
}

function RoundSchedule({ rounds }) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  return <div className="hackathon-detail-rounds">{rounds.map((round) => {
    const start = Date.parse(round.starts_at)
    const deadline = Date.parse(round.submission_deadline || round.ends_at)
    const notStarted = Number.isFinite(start) && now < start
    const closed = Number.isFinite(deadline) && now > deadline
    const state = notStarted ? `Round starts in ${countdownLabel(start - now)}` : closed ? 'Submission closed' : Number.isFinite(deadline) ? `Submission closes in ${countdownLabel(deadline - now)}` : 'Schedule to be announced'
    return <article key={round.name}><div><strong>{round.name}</strong><span>{round.description || 'Hackathon round'}</span></div><small>{dateLabel(round.starts_at)} · Deadline {dateLabel(round.submission_deadline || round.ends_at)}</small><b aria-live="polite">{state}</b></article>
  })}</div>
}
