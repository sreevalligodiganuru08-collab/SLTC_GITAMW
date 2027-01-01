import { useMemo, useState } from 'react'
import StatusBadge from '../StatusBadge.jsx'
import './hackathonRegistration.css'

// Every entry for one hackathon, solo and team, with who confirmed, who is still invited and
// what each entry pays. All figures come from the server's team records.

const rupees = (paise) => `₹${(Number(paise || 0) / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

function entryState(team, hackathon) {
  const fee = team.fee || {}
  const complete = !fee.problem
  const paid = team.payment?.status === 'successful'
  const registered = fee.fee_enabled ? paid : complete
  return { fee, complete, paid, registered, solo: fee.participation_type === 'solo' || fee.charged_as === 'solo', hackathon }
}

export default function LeadRegistrations({ teams, hackathon, onOpen }) {
  const [type, setType] = useState('')
  const [completion, setCompletion] = useState('')
  const [payment, setPayment] = useState('')
  const [college, setCollege] = useState('')
  const [branch, setBranch] = useState('')
  const colleges = useMemo(() => [...new Set(teams.flatMap((team) => (team.roster || []).map((member) => member.college).filter(Boolean)))].sort(), [teams])
  const branches = useMemo(() => [...new Set(teams.flatMap((team) => (team.roster || []).map((member) => member.branch).filter(Boolean)))].sort(), [teams])
  const rows = teams.map((team) => ({ team, ...entryState(team, hackathon) })).filter((row) => (
    (!type || (type === 'solo' ? row.solo : !row.solo))
    && (!completion || (completion === 'confirmed' ? row.complete : !row.complete))
    && (!payment || (payment === 'paid' ? row.paid : !row.paid))
    && (!college || (row.team.roster || []).some((member) => member.college === college))
    && (!branch || (row.team.roster || []).some((member) => member.branch === branch))
  ))
  const totals = teams.reduce((sum, team) => {
    const state = entryState(team, hackathon)
    sum.participants += state.fee.confirmed_members || 0
    sum.pending += state.fee.pending_invitations || 0
    if (state.solo) sum.solo += 1; else sum.teams += 1
    if (state.paid) sum.collected += team.payment.amount_paise || 0
    return sum
  }, { participants: 0, pending: 0, solo: 0, teams: 0, collected: 0 })
  const clear = () => { setType(''); setCompletion(''); setPayment(''); setCollege(''); setBranch('') }
  return (
    <section className="hreg-card hreg-lead" aria-labelledby="hreg-lead-title">
      <header><span className="portal-kicker">REGISTRATIONS</span><h3 id="hreg-lead-title">Registration management</h3><small>Solo and team entries, confirmed members, pending invitations and the amount each entry pays.</small></header>
      <div className="hreg-lead-stats">
        <div><span>Team entries</span><strong>{totals.teams}</strong></div>
        <div><span>Solo entries</span><strong>{totals.solo}</strong></div>
        <div><span>Confirmed participants</span><strong>{totals.participants}</strong></div>
        <div><span>Pending invitations</span><strong>{totals.pending}</strong></div>
        {hackathon.registration_fee_enabled && <div><span>Collected</span><strong>{rupees(totals.collected)}</strong></div>}
      </div>
      <div className="hreg-lead-filters" role="group" aria-label="Registration filters">
        <select value={type} onChange={(event) => setType(event.target.value)} aria-label="Entry type"><option value="">Solo and team</option><option value="solo">Solo</option><option value="team">Team</option></select>
        <select value={completion} onChange={(event) => setCompletion(event.target.value)} aria-label="Team status"><option value="">Confirmed and pending</option><option value="confirmed">Confirmed (complete)</option><option value="pending">Pending (incomplete)</option></select>
        {hackathon.registration_fee_enabled && <select value={payment} onChange={(event) => setPayment(event.target.value)} aria-label="Payment"><option value="">Paid and unpaid</option><option value="paid">Paid</option><option value="unpaid">Unpaid</option></select>}
        <select value={college} onChange={(event) => setCollege(event.target.value)} aria-label="College"><option value="">All colleges</option>{colleges.map((item) => <option key={item} value={item}>{item}</option>)}</select>
        <select value={branch} onChange={(event) => setBranch(event.target.value)} aria-label="Branch"><option value="">All branches</option>{branches.map((item) => <option key={item} value={item}>{item}</option>)}</select>
        <button type="button" className="portal-secondary-button" onClick={clear}>Clear</button>
      </div>
      {rows.length ? <div className="hreg-roster hreg-lead-table"><table>
        <thead><tr><th>Entry</th><th>Type</th><th>Leader</th><th>Members</th><th>Branch · Year</th><th>College</th>{hackathon.registration_fee_enabled && <th>Total fee</th>}{hackathon.registration_fee_enabled && <th>Payment</th>}<th>Registration</th><th><span className="sr-only">Roster</span></th></tr></thead>
        <tbody>{rows.map(({ team, fee, complete, paid, registered, solo }) => {
          const leader = (team.roster || []).find((member) => member.role === 'leader')
          return (
            <tr key={team.id}>
              <td data-label="Entry"><strong>{team.name}</strong><small>TEAM-{String(team.id).padStart(5, '0')}</small></td>
              <td data-label="Type">{solo ? 'Solo' : 'Team'}</td>
              <td data-label="Leader">{leader?.full_name || team.leader?.full_name}</td>
              <td data-label="Members">{fee.confirmed_members} confirmed{fee.pending_invitations ? <small>{fee.pending_invitations} invited</small> : null}{!solo && <small>Size {hackathon.min_team_size}–{hackathon.max_team_size}</small>}</td>
              <td data-label="Branch · Year">{(team.roster || []).map((member) => <small key={member.user_id}>{member.branch || '—'} · {member.year_label || '—'}</small>)}</td>
              <td data-label="College">{[...new Set((team.roster || []).map((member) => member.college).filter(Boolean))].map((item) => <small key={item}>{item}</small>)}</td>
              {hackathon.registration_fee_enabled && <td data-label="Total fee"><strong>{rupees(fee.amount_paise)}</strong><small>{fee.charged_members} × ₹{fee.fee_per_person}</small></td>}
              {hackathon.registration_fee_enabled && <td data-label="Payment"><StatusBadge status={team.payment?.status || 'awaiting_payment'} label={paid ? 'Paid' : undefined} /></td>}
              <td data-label="Registration"><StatusBadge status={registered ? 'confirmed' : 'pending'} label={registered ? 'Confirmed' : complete ? 'Awaiting payment' : 'Team incomplete'} /></td>
              <td><button type="button" className="portal-secondary-button" onClick={() => onOpen(team)}>View roster</button></td>
            </tr>
          )
        })}</tbody>
      </table></div> : <p className="hreg-note">{teams.length ? 'No registrations match these filters.' : 'No registrations yet.'}</p>}
    </section>
  )
}
