import { useCallback, useEffect, useMemo, useState } from 'react'
import { Download, History, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { downloadFromApi } from '../../lib/download.js'
import { dateTime } from './format.js'
import StatusBadge from '../StatusBadge.jsx'

const ACTION_LABELS = {
  session_created: 'Session created', session_updated: 'Session settings changed', session_closed: 'Session closed',
  session_reopened: 'Session reopened', session_qr_regenerated: 'New session QR', quiz_updated: 'Quiz questions saved',
  joined: 'Student joined', quiz_started: 'Quiz started', quiz_submitted: 'Quiz submitted', verified: 'Pass verified',
  manual_marked: 'Marked manually', corrected: 'Attendance corrected', exported: 'CSV exported',
  certificate_rule_updated: 'Certificate rule changed',
}

// Registered and attended participants for one bootcamp, with summary cards, filters,
// CSV export and the attendance audit history.
export default function AttendanceOverview({ bootcampId, refreshKey }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [list, setList] = useState('registered')
  const [filter, setFilter] = useState({ search: '', department: '', session: '' })
  const [log, setLog] = useState(null)

  const load = useCallback(async () => {
    try {
      setData(await portalApi(`/api/bootcamps/${bootcampId}/attendance-dashboard/`))
      setError('')
    } catch (loadError) {
      setError(loadError.message || 'Attendance could not be loaded.')
    }
  }, [bootcampId])
  useEffect(() => { load() }, [load, refreshKey])

  async function openLog() {
    try {
      setLog(await portalApi(`/api/bootcamps/${bootcampId}/attendance-log/`))
    } catch (logError) {
      setError(logError.message || 'The audit history could not be loaded.')
    }
  }

  const departments = useMemo(() => [...new Set((data?.participants || []).map((row) => row.department).filter(Boolean))].sort(), [data])
  const rows = useMemo(() => (data?.participants || []).filter((row) => {
    const attended = filter.session ? row.sessions[filter.session] === 'present' : row.attended_sessions > 0
    if (list === 'attended' && !attended) return false
    if (list === 'absent' && attended) return false
    if (filter.department && row.department !== filter.department) return false
    const query = filter.search.trim().toLowerCase()
    return !query || [row.name, row.username, row.college_id, row.email].some((value) => String(value || '').toLowerCase().includes(query))
  }), [data, filter, list])

  if (error && !data) return <div className="ep-alert error" role="alert"><span>{error}</span></div>
  if (!data) return <div className="ep-section"><p className="ep-muted">Loading attendance…</p></div>
  const { summary, sessions } = data

  return (
    <section className="ep-section">
      <div className="ep-head">
        <div><span className="portal-kicker">ATTENDANCE OVERVIEW</span><h3>Participants and attendance</h3>{data.pending_registrations > 0 && <p className="ep-small">{data.pending_registrations} registration{data.pending_registrations === 1 ? ' is' : 's are'} still pending approval and not counted.</p>}</div>
        <div className="ep-actions">
          <button type="button" className="portal-secondary-button" onClick={openLog}><History size={15} /> Audit history</button>
          <button type="button" className="portal-secondary-button" onClick={() => downloadFromApi(`/api/bootcamps/${bootcampId}/attendance-export/`, `attendance-bootcamp-${bootcampId}.csv`).catch((exportError) => setError(exportError.message))}><Download size={15} /> Export CSV</button>
        </div>
      </div>
      {error && <div className="ep-alert error" role="alert"><span>{error}</span></div>}
      <div className="ep-stats">
        <article className="ep-stat"><span>Registered</span><strong>{summary.registered}</strong></article>
        <article className="ep-stat"><span>Attended</span><strong>{summary.attended}</strong></article>
        <article className="ep-stat"><span>Absent</span><strong>{summary.absent}</strong></article>
        <article className="ep-stat"><span>Quiz completions</span><strong>{summary.task_completions}</strong></article>
        <article className="ep-stat gold"><span>Attendance</span><strong>{summary.attendance_percentage}%</strong></article>
        <article className="ep-stat"><span>Avg. per session</span><strong>{summary.session_attendance_percentage}%</strong></article>
      </div>
      <div className="ep-tabs" role="tablist" aria-label="Participant lists">
        {[['registered', `Registered (${summary.registered})`], ['attended', 'Attended'], ['absent', 'Absent']].map(([id, label]) => (
          <button key={id} type="button" role="tab" aria-selected={list === id} className={list === id ? 'active' : ''} onClick={() => setList(id)}>{label}</button>
        ))}
      </div>
      <div className="ep-filters">
        <input type="search" placeholder="Search name, ID or email" value={filter.search} onChange={(event) => setFilter({ ...filter, search: event.target.value })} aria-label="Search participants" />
        <select value={filter.department} onChange={(event) => setFilter({ ...filter, department: event.target.value })} aria-label="Filter by department">
          <option value="">All departments</option>{departments.map((department) => <option key={department}>{department}</option>)}
        </select>
        <select value={filter.session} onChange={(event) => setFilter({ ...filter, session: event.target.value })} aria-label="Filter by session">
          <option value="">Any session</option>{sessions.map((session) => <option key={session.id} value={String(session.id)}>{session.title}</option>)}
        </select>
      </div>
      {rows.length ? (
        <div className="ep-table-wrap"><table className="ep-table">
          <thead><tr><th>Participant</th><th>Department</th><th>Year</th>{sessions.map((session) => <th key={session.id} title={session.title}>{session.title}</th>)}<th>Attended</th><th>Quizzes</th></tr></thead>
          <tbody>{rows.map((row) => (
            <tr key={row.registration_id}>
              <td><strong>{row.name}</strong><small>{row.college_id || row.username}</small></td>
              <td>{row.department || '—'}</td>
              <td>{row.year_of_study || '—'}</td>
              {sessions.map((session) => { const status = row.sessions[String(session.id)]; return <td key={session.id}><StatusBadge className="ep-badge" status={status === 'present' ? 'present' : 'absent'} /></td> })}
              <td>{row.attended_sessions}/{sessions.length}</td>
              <td>{row.quiz_passes}</td>
            </tr>
          ))}</tbody>
        </table></div>
      ) : <div className="portal-empty"><strong>No participants in this list</strong><p>{summary.registered ? 'Try a different filter.' : 'Approve registrations to see participants here.'}</p></div>}

      {log && (
        <div className="ep-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setLog(null) }}>
          <section className="ep-modal wide" role="dialog" aria-modal="true" aria-label="Attendance audit history">
            <div className="ep-modal-head"><div><span className="portal-kicker">AUDIT HISTORY</span><h2>Attendance changes</h2></div><button type="button" className="ep-icon-button" onClick={() => setLog(null)} aria-label="Close"><X size={17} /></button></div>
            {log.length ? (
              <div className="ep-table-wrap"><table className="ep-table">
                <thead><tr><th>When</th><th>Action</th><th>Session</th><th>Participant</th><th>By</th><th>Details</th></tr></thead>
                <tbody>{log.map((entry) => (
                  <tr key={entry.id}>
                    <td>{dateTime(entry.created_at)}</td>
                    <td>{ACTION_LABELS[entry.action] || entry.action}</td>
                    <td>{entry.session || '—'}</td>
                    <td>{entry.participant || '—'}</td>
                    <td>{entry.actor || '—'}</td>
                    <td><small>{[entry.details?.reason && `Reason: ${entry.details.reason}`, entry.details?.method, entry.details?.from_status && `${entry.details.from_status} → ${entry.details.to_status}`, entry.details?.percentage != null && `${entry.details.percentage}%`].filter(Boolean).join(' · ') || '—'}</small></td>
                  </tr>
                ))}</tbody>
              </table></div>
            ) : <p className="ep-muted">No attendance activity yet.</p>}
          </section>
        </div>
      )}
    </section>
  )
}
