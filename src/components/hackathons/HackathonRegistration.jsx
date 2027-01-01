import { useEffect, useMemo, useState } from 'react'
import { Check, Copy, Mail, Plus, RefreshCw, Send, ShieldCheck, Trash2, User, UserPlus, UsersRound, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import StatusBadge from '../StatusBadge.jsx'
import './hackathonRegistration.css'

// The whole registration on one page: how you take part, your details, your team and
// invitations, then the amount due. Every rule is enforced again by the server.

const FALLBACK_YEARS = [
  { value: '1', label: '1st Year' }, { value: '2', label: '2nd Year' }, { value: '3', label: '3rd Year' },
  { value: '4', label: '4th Year' }, { value: 'other', label: 'Other' },
]
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const OTHER = '__other__'

const rupees = (paise) => `₹${(Number(paise || 0) / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
const money = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

function dateLabel(value) {
  if (!value) return 'Not set'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Not set' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

function participantProblems(details) {
  const problems = {}
  if ((details.full_name || '').trim().length < 2) problems.full_name = 'Enter your full name.'
  if (!details.year_of_study) problems.year_of_study = 'Choose your year of study.'
  if (!(details.branch || '').trim()) problems.branch = 'Enter your branch.'
  if (!(details.college || '').trim()) problems.college = 'Enter your college.'
  return problems
}

function emailProblems(emails, { ownEmail, limit }) {
  const filled = emails.map((value) => value.trim().toLowerCase()).filter(Boolean)
  const seen = new Set()
  for (const email of filled) {
    if (!EMAIL.test(email)) return `“${email}” is not a valid email address.`
    if (email === (ownEmail || '').toLowerCase()) return 'You lead the team; invite your teammates, not yourself.'
    if (seen.has(email)) return `${email} is listed more than once.`
    seen.add(email)
  }
  if (filled.length > limit) return `You can invite ${limit} more ${limit === 1 ? 'person' : 'people'} at most.`
  return ''
}

function feeText(hackathon) {
  if (!hackathon.registration_fee_enabled) return 'No registration fee'
  const parts = []
  if (hackathon.allow_teams) parts.push(`${money(hackathon.registration_fee_per_person)} per team member`)
  if (hackathon.allow_solo) parts.push(`${money(hackathon.solo_registration_fee ?? hackathon.registration_fee_per_person)} solo`)
  return parts.join(' · ')
}

function modeText(hackathon) {
  return [hackathon.allow_solo && 'Solo', hackathon.allow_teams && `Teams of ${hackathon.min_team_size}–${hackathon.max_team_size}`].filter(Boolean).join(' · ') || 'Not accepting entries'
}

function Steps({ current, done }) {
  const steps = ['Participation', 'Your details', 'Team', 'Payment']
  return (
    <ol className="hreg-steps" aria-label="Registration progress">
      {steps.map((label, index) => {
        const state = done.includes(index) ? 'is-done' : index === current ? 'is-current' : ''
        return <li key={label} className={state} aria-current={index === current ? 'step' : undefined}><span>{done.includes(index) ? <Check size={13} /> : index + 1}</span>{label}</li>
      })}
    </ol>
  )
}

function Field({ label, error, children, hint }) {
  return <label className={`hreg-field${error ? ' has-error' : ''}`}><span>{label}</span>{children}{hint && !error && <small>{hint}</small>}{error && <small className="hreg-error" role="alert">{error}</small>}</label>
}

function ParticipantForm({ value, onChange, options, errors, email }) {
  const branches = options?.branches || []
  const listed = branches.includes(value.branch)
  const [branchChoice, setBranchChoice] = useState(value.branch && !listed ? OTHER : value.branch || '')
  useEffect(() => { setBranchChoice(value.branch && !branches.includes(value.branch) ? OTHER : value.branch || '') }, [options])
  const set = (key) => (event) => onChange({ ...value, [key]: event.target.value })
  return (
    <div className="hreg-details-grid">
      <Field label="Full name" error={errors.full_name}><input value={value.full_name} maxLength={160} onChange={set('full_name')} autoComplete="name" /></Field>
      <Field label="Registered email" hint="Taken from your account. Invitations are matched to it."><input value={email || ''} readOnly aria-readonly="true" /></Field>
      <Field label="Year of study" error={errors.year_of_study}>
        <select value={value.year_of_study} onChange={set('year_of_study')}><option value="">Select year</option>{(options?.years || FALLBACK_YEARS).map((year) => <option key={year.value} value={year.value}>{year.label}</option>)}</select>
      </Field>
      <Field label="Branch" error={errors.branch}>
        <select value={branchChoice} onChange={(event) => { setBranchChoice(event.target.value); onChange({ ...value, branch: event.target.value === OTHER ? '' : event.target.value }) }}>
          <option value="">Select branch</option>{branches.map((branch) => <option key={branch} value={branch}>{branch}</option>)}<option value={OTHER}>Other (type it)</option>
        </select>
        {branchChoice === OTHER && <input className="hreg-other-input" value={value.branch} maxLength={80} onChange={set('branch')} placeholder="Your branch" aria-label="Your branch" />}
      </Field>
      <Field label="College" error={errors.college} hint="Change this if you study at another college."><input value={value.college} maxLength={200} onChange={set('college')} autoComplete="organization" /></Field>
    </div>
  )
}

function EmailList({ emails, setEmails, limit, disabled }) {
  const update = (index, text) => setEmails(emails.map((item, position) => position === index ? text : item))
  return (
    <div className="hreg-emails">
      {emails.map((email, index) => (
        <div className="hreg-email-row" key={index}>
          <Mail size={16} aria-hidden="true" />
          <input type="email" value={email} disabled={disabled} onChange={(event) => update(index, event.target.value)} placeholder="teammate@example.com" aria-label={`Teammate ${index + 1} email`} />
          <button type="button" className="hreg-icon-button" disabled={disabled} onClick={() => setEmails(emails.length === 1 ? [''] : emails.filter((_, position) => position !== index))} aria-label={`Remove teammate ${index + 1}`}><Trash2 size={15} /></button>
        </div>
      ))}
      <button type="button" className="portal-secondary-button hreg-add" disabled={disabled || emails.length >= limit} onClick={() => setEmails([...emails, ''])}><Plus size={15} /> Add teammate</button>
      <small>{limit > 0 ? `Up to ${limit} more teammate${limit === 1 ? '' : 's'} can be invited.` : 'The team has no open places.'}</small>
    </div>
  )
}

export function Roster({ team }) {
  const invitations = (team.invitations || []).filter((item) => item.status !== 'accepted')
  return (
    <div className="hreg-roster">
      <table>
        <thead><tr><th>Participant</th><th>Branch</th><th>Year</th><th>College</th><th>Role</th><th>Status</th></tr></thead>
        <tbody>
          {(team.roster || []).map((member) => (
            <tr key={`m-${member.user_id}`}>
              <td data-label="Participant"><strong>{member.full_name}</strong><small>{member.email}</small></td>
              <td data-label="Branch">{member.branch || '—'}</td>
              <td data-label="Year">{member.year_label || '—'}</td>
              <td data-label="College">{member.college || '—'}</td>
              <td data-label="Role">{member.role === 'leader' ? 'Team leader' : 'Member'}</td>
              <td data-label="Status"><StatusBadge status="confirmed" /></td>
            </tr>
          ))}
          {invitations.map((invite) => (
            <tr key={`i-${invite.id}`} className="is-invited">
              <td data-label="Participant"><strong>{invite.email}</strong><small>Invited · not yet registered</small></td>
              <td data-label="Branch">—</td><td data-label="Year">—</td><td data-label="College">—</td>
              <td data-label="Role">Invitee</td>
              <td data-label="Status"><StatusBadge status={invite.status} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function PaymentSummary({ team, isLeader, busy, paymentDraft, onPrepare, onPay, onRefresh }) {
  const fee = team.fee || {}
  // The team serializer always returns a payment placeholder; a payment exists only once locked.
  const payment = fee.locked ? team.payment : null
  const paid = payment?.status === 'successful'
  if (!fee.fee_enabled) {
    return (
      <section className="hreg-card hreg-payment" aria-labelledby="hreg-pay-title">
        <header><span className="portal-kicker">STEP 4 · PAYMENT</span><h3 id="hreg-pay-title">No registration fee</h3></header>
        {fee.problem ? <p className="hreg-callout is-warning">{fee.problem}</p> : <p className="hreg-callout is-ok"><Check size={16} /> Your registration is complete. No payment is needed.</p>}
      </section>
    )
  }
  const draftReady = paymentDraft?.teamId === team.id && paymentDraft.payment?.status !== 'successful'
  return (
    <section className="hreg-card hreg-payment" aria-labelledby="hreg-pay-title">
      <header><span className="portal-kicker">STEP 4 · PAYMENT</span><h3 id="hreg-pay-title">{paid ? 'Payment successful' : 'Amount due'}</h3>{payment?.status && <StatusBadge status={payment.status} />}</header>
      <dl className="hreg-calc">
        <div><dt>Entry</dt><dd>{fee.participation_type === 'solo' ? 'Solo participant' : `Team · ${fee.confirmed_members} confirmed member${fee.confirmed_members === 1 ? '' : 's'}`}</dd></div>
        <div><dt>{fee.charged_as === 'solo' ? 'Solo fee' : 'Fee per participant'}</dt><dd>{money(fee.fee_per_person)}</dd></div>
        <div><dt>Participants charged</dt><dd>× {fee.charged_members}</dd></div>
        {fee.pending_invitations > 0 && !fee.locked && <div className="is-muted"><dt>Pending invitations</dt><dd>{fee.pending_invitations} · not charged</dd></div>}
        <div className="hreg-total"><dt>Total</dt><dd>{rupees(fee.amount_paise)}</dd></div>
      </dl>
      {fee.locked && !paid && <p className="hreg-note">The roster and amount are fixed now that payment has started.</p>}
      {!fee.locked && fee.participation_type !== 'solo' && <p className="hreg-note">Only confirmed members are charged. The total updates when an invited teammate registers.</p>}
      {fee.problem && !fee.locked && <p className="hreg-callout is-warning">{fee.problem}</p>}
      {payment?.reference && <small>Verified payment reference: {payment.reference}</small>}
      {paid && payment?.successful_at && <small>Paid {dateLabel(payment.successful_at)}</small>}
      {draftReady && isLeader && (
        <div className="hreg-review">
          <strong>Review and pay</strong>
          <span>{paymentDraft.payment.participant_count} × {money(paymentDraft.payment.fee_per_person)} = <b>{rupees(paymentDraft.payment.amount_paise)}</b></span>
          <p>Checkout shows the methods available on this device. On desktop, use the displayed UPI QR or another method.</p>
          <button type="button" className="portal-primary-button" disabled={busy || !paymentDraft.key_id} onClick={onPay}>Pay {rupees(paymentDraft.payment.amount_paise)}</button>
        </div>
      )}
      {!paid && (
        <div className="hreg-actions">
          {isLeader ? !draftReady && <button type="button" className="portal-primary-button" disabled={busy || !fee.payable} onClick={() => onPrepare(team, fee.amount_paise)}>
            {payment?.status === 'failed' || payment?.status === 'cancelled' ? 'Prepare a safe retry' : payment ? 'Review payment' : fee.locked ? 'Review payment' : `Continue to payment · ${rupees(fee.amount_paise)}`}
          </button> : <small>The team leader completes the payment for the whole team.</small>}
          {payment && payment.status !== 'awaiting_payment' && <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => onRefresh(team)}><RefreshCw size={15} /> Check payment status</button>}
        </div>
      )}
    </section>
  )
}

export default function HackathonRegistration({
  hackathon, team, user, busy, act, domainPicker, domainReady, domainIds,
  paymentDraft, preparePayment, startPaymentCheckout, refreshPayment, inviteFromLink, onResult,
}) {
  const [options, setOptions] = useState(null)
  const [mode, setMode] = useState('')
  const [details, setDetails] = useState({ full_name: '', year_of_study: '', branch: '', college: '' })
  const [touched, setTouched] = useState(false)
  const [teamName, setTeamName] = useState('')
  const [emails, setEmails] = useState([''])
  const [code, setCode] = useState('')
  const [preview, setPreview] = useState(null)
  const [previewError, setPreviewError] = useState('')
  const [checking, setChecking] = useState(false)
  const [moreEmails, setMoreEmails] = useState([''])
  const [formError, setFormError] = useState('')
  const [shareCode, setShareCode] = useState('')

  const allowed = useMemo(() => [
    hackathon.allow_solo && 'solo', hackathon.allow_teams && 'create', hackathon.allow_teams && 'join',
  ].filter(Boolean), [hackathon.allow_solo, hackathon.allow_teams])

  useEffect(() => {
    let active = true
    portalApi('/api/hackathon-registration/options/').then((data) => {
      if (!active) return
      setOptions(data)
      setDetails((current) => current.full_name ? current : data.participant)
    }).catch(() => setOptions({ years: FALLBACK_YEARS, branches: [], participant: null }))
    return () => { active = false }
  }, [])

  useEffect(() => { if (!allowed.includes(mode)) setMode(allowed.length === 1 ? allowed[0] : '') }, [allowed])

  async function checkCode(value = code) {
    const trimmed = value.trim()
    if (!trimmed) { setPreviewError('Enter the invitation code from your email.'); return }
    setChecking(true); setPreviewError(''); setPreview(null)
    try {
      setPreview(await portalApi('/api/hackathons/teams/invitation/', { method: 'POST', body: JSON.stringify({ invite_code: trimmed }) }))
    } catch (error) {
      setPreviewError(error.message || 'This invitation code is invalid.')
    } finally { setChecking(false) }
  }

  useEffect(() => {
    if (!inviteFromLink || team) return
    setMode('join'); setCode(inviteFromLink); checkCode(inviteFromLink)
  }, [inviteFromLink, team])

  const errors = touched ? participantProblems(details) : {}
  const createLimit = Math.max(0, hackathon.max_team_size - 1)
  const createEmailError = mode === 'create' ? emailProblems(emails, { ownEmail: user?.email, limit: createLimit }) : ''
  const registrationOpen = !hackathon.registration_deadline || new Date(hackathon.registration_deadline) >= new Date()

  async function register(event) {
    event.preventDefault()
    setTouched(true); setFormError('')
    if (Object.keys(participantProblems(details)).length) { setFormError('Check your details above.'); return }
    if (mode === 'create' && !teamName.trim()) { setFormError('Enter a team name.'); return }
    if (createEmailError) { setFormError(createEmailError); return }
    if (mode !== 'join' && !domainReady) { setFormError('Choose a domain before registering.'); return }
    if (mode === 'join' && !preview?.can_join) { setFormError(preview?.problem || 'Check the invitation code first.'); return }
    const participant = { ...details, full_name: details.full_name.trim(), branch: details.branch.trim(), college: details.college.trim() }
    await act(async () => {
      if (mode === 'join') {
        await portalApi('/api/hackathons/teams/join/', { method: 'POST', body: JSON.stringify({ invite_code: code.trim(), participant }) })
        onResult?.({ message: 'You joined the team. Your details are saved.' })
        return
      }
      const result = await portalApi(`/api/hackathons/${hackathon.id}/teams/`, {
        method: 'POST',
        body: JSON.stringify({
          participation_type: mode === 'solo' ? 'solo' : 'team', name: mode === 'solo' ? '' : teamName.trim(), participant,
          selected_domain_ids: domainIds, invite_emails: mode === 'create' ? emails.map((item) => item.trim()).filter(Boolean) : [],
        }),
      })
      setShareCode(result.invite_code || '')
      onResult?.({ message: mode === 'solo' ? 'You are registered as a solo participant.' : 'Team created. You are the team leader.', sent: result.invitations_sent || [], failed: result.invitations_failed || [] })
    })
  }

  async function decline() {
    await act(async () => {
      await portalApi('/api/hackathons/teams/invitation/decline/', { method: 'POST', body: JSON.stringify({ invite_code: code.trim() }) })
      setPreview(null); setCode('')
    }, 'Invitation declined.')
  }

  // ------------------------------------------------------------------ already registered
  if (team) {
    const isLeader = team.leader?.id === user?.id
    const fee = team.fee || {}
    const locked = Boolean(fee.locked)
    const activeInvites = (team.invitations || []).filter((item) => ['pending', 'sent', 'failed'].includes(item.status)).length
    const openSlots = Math.max(0, hackathon.max_team_size - (team.member_count || 0) - activeInvites)
    const moreError = emailProblems(moreEmails, { ownEmail: user?.email, limit: openSlots })
    const complete = fee.participation_type === 'solo' || (fee.confirmed_members >= hackathon.min_team_size && fee.confirmed_members <= hackathon.max_team_size)
    const paid = team.payment?.status === 'successful' || (!fee.fee_enabled && !fee.problem)
    const sendMore = () => act(async () => {
      const result = await portalApi(`/api/teams/${team.id}/invitations/`, { method: 'POST', body: JSON.stringify({ emails: moreEmails.map((item) => item.trim()).filter(Boolean) }) })
      setMoreEmails([''])
      onResult?.({ sent: result.sent, failed: result.failed })
    })
    const invitationAction = (invite, action) => act(async () => {
      const result = await portalApi(`/api/team-invitations/${invite.id}/${action}/`, { method: 'POST', body: JSON.stringify({}) })
      if (action === 'resend') onResult?.({ sent: result.sent ? [invite.email] : [], failed: result.sent ? [] : [invite.email] })
    }, action === 'revoke' ? `Invitation to ${invite.email} withdrawn.` : undefined)
    return (
      <div className="hreg" aria-live="polite">
        <Steps current={paid ? 4 : complete ? 3 : 2} done={[0, 1, ...(complete ? [2] : []), ...(paid ? [3] : [])]} />
        <section className="hreg-card hreg-status">
          <div>
            <span className="portal-kicker">{fee.participation_type === 'solo' ? 'SOLO ENTRY' : 'YOUR TEAM'}</span>
            <h3>{team.name}</h3>
            <p>{fee.participation_type === 'solo' ? 'You are registered as an individual participant.' : `${fee.confirmed_members} of ${hackathon.max_team_size} places confirmed${fee.pending_invitations ? ` · ${fee.pending_invitations} invitation${fee.pending_invitations === 1 ? '' : 's'} pending` : ''}. ${isLeader ? 'You lead this team.' : `Led by ${team.leader?.full_name}.`}`}</p>
          </div>
          <div className="hreg-status-flags">
            <StatusBadge status={complete ? 'confirmed' : 'pending'} label={fee.participation_type === 'solo' ? 'Entry confirmed' : complete ? 'Team complete' : 'Team incomplete'} />
            {fee.fee_enabled && <StatusBadge status={fee.locked ? team.payment?.status : 'awaiting_payment'} />}
          </div>
          <p className="hreg-next"><strong>Next:</strong> {paid ? 'Nothing more is needed. Watch this page for rounds and problem statements.' : !complete ? `Wait for ${hackathon.min_team_size - fee.confirmed_members} more teammate${hackathon.min_team_size - fee.confirmed_members === 1 ? '' : 's'} to register, or invite more.` : isLeader ? 'Review the amount below and complete payment.' : 'Your team leader completes the payment.'}</p>
        </section>

        {fee.participation_type !== 'solo' && <section className="hreg-card" aria-labelledby="hreg-roster-title">
          <header><span className="portal-kicker">STEP 3 · TEAM ROSTER</span><h3 id="hreg-roster-title">Who has confirmed</h3><small>Invited people appear as confirmed only after they register with their own details.</small></header>
          <Roster team={team} />
        </section>}

        {fee.participation_type !== 'solo' && isLeader && <section className="hreg-card" aria-labelledby="hreg-invites-title">
          <header><span className="portal-kicker">INVITATIONS</span><h3 id="hreg-invites-title">Invitation status</h3></header>
          {(team.invitations || []).length ? <ul className="hreg-invites">{team.invitations.map((invite) => (
            <li key={invite.id}>
              <div><strong>{invite.email}</strong><small>{invite.status === 'accepted' ? 'Joined the team' : invite.status === 'failed' ? 'The email could not be sent. Retry below.' : invite.last_sent_at ? `Sent ${dateLabel(invite.last_sent_at)} · expires ${dateLabel(invite.expires_at)}` : `Expires ${dateLabel(invite.expires_at)}`}</small></div>
              <StatusBadge status={invite.status} />
              {!locked && <div className="hreg-invite-actions">
                {invite.can_resend && <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => invitationAction(invite, 'resend')}><Send size={14} /> {invite.status === 'failed' ? 'Retry' : 'Resend'}</button>}
                {invite.can_revoke && <button type="button" className="hreg-text-button" disabled={busy} onClick={() => invitationAction(invite, 'revoke')}><X size={14} /> Withdraw</button>}
              </div>}
            </li>
          ))}</ul> : <p className="hreg-note">No email invitations yet.</p>}
          {!locked && registrationOpen && openSlots > 0 && <div className="hreg-more">
            <strong>Invite more teammates</strong>
            <EmailList emails={moreEmails} setEmails={setMoreEmails} limit={openSlots} disabled={busy} />
            {moreEmails.some((item) => item.trim()) && moreError && <small className="hreg-error" role="alert">{moreError}</small>}
            <button type="button" className="portal-primary-button" disabled={busy || !moreEmails.some((item) => item.trim()) || Boolean(moreError)} onClick={sendMore}><UserPlus size={15} /> Send invitations</button>
          </div>}
          {locked && <p className="hreg-note">The roster is locked because payment has started.</p>}
          {shareCode && <div className="hreg-share"><ShieldCheck size={16} /><div><strong>Shareable one-time code</strong><code>{shareCode}</code><small>Anyone with this code can take one place. Prefer email invitations.</small></div><button type="button" className="hreg-icon-button" onClick={() => navigator.clipboard?.writeText(shareCode)} aria-label="Copy code"><Copy size={15} /></button></div>}
        </section>}

        {!locked && <section className="hreg-card hreg-team-actions" aria-label="Team actions">
          {isLeader && fee.participation_type !== 'solo' && (team.roster || []).length > 1 && <label className="hreg-field hreg-inline-field"><span>Transfer leadership</span>
            <select defaultValue="" onChange={(event) => { const id = Number(event.target.value); event.target.value = ''; if (id) act(() => portalApi(`/api/teams/${team.id}/leadership/`, { method: 'POST', body: JSON.stringify({ user_id: id }) }), 'Team leadership transferred.') }}>
              <option value="" disabled>Select a teammate</option>{team.roster.filter((member) => member.user_id !== user?.id).map((member) => <option key={member.user_id} value={member.user_id}>{member.full_name}</option>)}
            </select></label>}
          {isLeader && fee.participation_type !== 'solo' && registrationOpen && <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => act(async () => { const result = await portalApi(`/api/teams/${team.id}/invite/`, { method: 'POST', body: JSON.stringify({}) }); setShareCode(result.invite_code) }, 'A new shareable one-time code was created.')}><ShieldCheck size={15} /> Create a shareable code</button>}
          <button type="button" className="hreg-text-button" disabled={busy} onClick={() => { if (window.confirm(fee.participation_type === 'solo' || (team.roster || []).length === 1 ? 'Withdraw this registration?' : 'Leave this team?')) act(() => portalApi(`/api/teams/${team.id}/leave/`, { method: 'POST', body: JSON.stringify({}) }), fee.participation_type === 'solo' ? 'Your registration was withdrawn.' : 'You left the team.') }}>{fee.participation_type === 'solo' || (team.roster || []).length === 1 ? 'Withdraw registration' : 'Leave team'}</button>
        </section>}

        <PaymentSummary team={team} isLeader={isLeader} busy={busy} paymentDraft={paymentDraft} onPrepare={preparePayment} onPay={startPaymentCheckout} onRefresh={refreshPayment} />
      </div>
    )
  }

  // ------------------------------------------------------------------ new registration
  const spotsLeft = preview?.team?.spots_left
  const choices = [
    ['solo', User, 'Register solo', 'Take part on your own.'],
    ['create', UsersRound, 'Create a team', `Lead a team of ${hackathon.min_team_size}–${hackathon.max_team_size} and invite teammates by email.`],
    ['join', UserPlus, 'Join a team', 'Use the invitation link or code you received.'],
  ].filter(([key]) => allowed.includes(key))
  const stepNow = !mode ? 0 : Object.keys(participantProblems(details)).length ? 1 : 2
  return (
    <form className="hreg" onSubmit={register} noValidate>
      <Steps current={stepNow} done={[...(mode ? [0] : []), ...(mode && !Object.keys(participantProblems(details)).length ? [1] : [])]} />

      <section className="hreg-card hreg-info" aria-labelledby="hreg-info-title">
        {hackathon.banner_download && <img src={hackathon.banner_download} alt="" className="hreg-poster" />}
        <div>
          <span className="portal-kicker">REGISTRATION</span>
          <h3 id="hreg-info-title">{hackathon.title}</h3>
          {hackathon.description && <p className="hreg-description">{hackathon.description}</p>}
          <dl className="hreg-facts">
            <div><dt>Registration closes</dt><dd>{dateLabel(hackathon.registration_deadline)}</dd></div>
            <div><dt>Participation</dt><dd>{modeText(hackathon)}</dd></div>
            <div><dt>Fee</dt><dd>{feeText(hackathon)}</dd></div>
          </dl>
          {(hackathon.rules || hackathon.eligibility) && <details className="hreg-rules"><summary>Rules and eligibility</summary>{hackathon.eligibility && <p><strong>Eligibility:</strong> {hackathon.eligibility}</p>}{hackathon.rules && <p>{hackathon.rules}</p>}</details>}
        </div>
      </section>

      <section className="hreg-card" aria-labelledby="hreg-mode-title">
        <header><span className="portal-kicker">STEP 1</span><h3 id="hreg-mode-title">How will you take part?</h3></header>
        <div className="hreg-choices" role="radiogroup" aria-labelledby="hreg-mode-title">
          {choices.map(([key, Icon, title, text]) => (
            <label key={key} className={`hreg-choice${mode === key ? ' is-selected' : ''}`}>
              <input type="radio" name="hreg-mode" value={key} checked={mode === key} onChange={() => { setMode(key); setFormError('') }} />
              <Icon size={22} aria-hidden="true" /><strong>{title}</strong><span>{text}</span>
              {key !== 'join' && hackathon.registration_fee_enabled && <em>{key === 'solo' ? money(hackathon.solo_registration_fee ?? hackathon.registration_fee_per_person) : `${money(hackathon.registration_fee_per_person)} per member`}</em>}
            </label>
          ))}
        </div>
      </section>

      {mode === 'join' && <section className="hreg-card" aria-labelledby="hreg-join-title">
        <header><span className="portal-kicker">INVITATION</span><h3 id="hreg-join-title">Your invitation</h3><small>Opened from the email link? The code is already filled in.</small></header>
        <div className="hreg-code-row">
          <input value={code} onChange={(event) => { setCode(event.target.value); setPreview(null); setPreviewError('') }} placeholder="Invitation code" aria-label="Invitation code" autoComplete="off" spellCheck="false" />
          <button type="button" className="portal-secondary-button" disabled={checking || !code.trim()} onClick={() => checkCode()}>{checking ? 'Checking…' : 'Check code'}</button>
        </div>
        {previewError && <p className="hreg-callout is-error" role="alert">{previewError}</p>}
        {preview && <div className={`hreg-team-preview${preview.can_join ? '' : ' is-blocked'}`}>
          <UsersRound size={22} aria-hidden="true" />
          <div>
            <strong>{preview.team.name}</strong>
            <span>{preview.hackathon.title} · led by {preview.team.leader_name}</span>
            <span>{preview.team.member_count} of {preview.team.max_team_size} places taken · {spotsLeft} left{preview.team.domain ? ` · ${preview.team.domain}` : ''}</span>
            {preview.invitation.expires_at && <small>Invitation expires {dateLabel(preview.invitation.expires_at)}</small>}
          </div>
          {preview.can_join ? <StatusBadge status="open" label="You can join" /> : <p className="hreg-callout is-error">{preview.problem}</p>}
          {preview.invitation.personal && preview.can_join && <button type="button" className="hreg-text-button" disabled={busy} onClick={decline}>Decline invitation</button>}
        </div>}
      </section>}

      {mode && <section className="hreg-card" aria-labelledby="hreg-details-title">
        <header><span className="portal-kicker">STEP 2</span><h3 id="hreg-details-title">Your details</h3><small>Prefilled from your profile. Correct anything that is wrong; this registration keeps its own copy.</small></header>
        <ParticipantForm value={details} onChange={(next) => { setDetails(next); setFormError('') }} options={options} errors={errors} email={user?.email} />
      </section>}

      {(mode === 'create' || mode === 'solo') && <section className="hreg-card" aria-labelledby="hreg-team-title">
        <header><span className="portal-kicker">STEP 3</span><h3 id="hreg-team-title">{mode === 'solo' ? 'Domain' : 'Your team'}</h3></header>
        {mode === 'create' && <>
          <Field label="Team name"><input value={teamName} maxLength={120} onChange={(event) => setTeamName(event.target.value)} placeholder="Choose a team name" /></Field>
          <div className="hreg-leader"><ShieldCheck size={16} /><span>You will be the team leader: <strong>{details.full_name || user?.full_name}</strong></span></div>
          <strong className="hreg-subhead">Invite teammates by email</strong>
          <EmailList emails={emails} setEmails={setEmails} limit={createLimit} disabled={busy} />
          {createEmailError && emails.some((item) => item.trim()) && <small className="hreg-error" role="alert">{createEmailError}</small>}
          <p className="hreg-note">Each teammate gets a personal link that only works for their email. You can also invite people later, until payment starts.</p>
        </>}
        <div className="hreg-domain">{domainPicker}</div>
      </section>}

      {mode && <section className="hreg-card hreg-submit">
        {mode !== 'join' && hackathon.registration_fee_enabled && <p className="hreg-note">{mode === 'solo'
          ? <>You will pay <strong>{money(hackathon.solo_registration_fee ?? hackathon.registration_fee_per_person)}</strong> after registering.</>
          : <>The team pays <strong>{money(hackathon.registration_fee_per_person)}</strong> for each confirmed member, once at least {hackathon.min_team_size} have registered.</>}</p>}
        {formError && <p className="hreg-callout is-error" role="alert">{formError}</p>}
        <button className="portal-primary-button" disabled={busy || !registrationOpen || (mode === 'join' && !preview?.can_join)}>
          {mode === 'solo' ? 'Register as solo participant' : mode === 'create' ? 'Create team and register' : 'Join team'}
        </button>
        {!registrationOpen && <small>Registration has closed.</small>}
      </section>}
    </form>
  )
}
