import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { Camera, CameraOff, Download, ImageUp, UserCheck, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { downloadFromApi } from '../../lib/download.js'
import { createScanGate, decodeQrImage, describeScanResult, isPassPayload, validateQrImage } from '../../lib/attendanceQr.js'
import QrCameraScanner from './QrCameraScanner.jsx'
import { PASS_LABELS, dateTime } from './format.js'
import StatusBadge from '../StatusBadge.jsx'

// Verify personal passes for one session (lead camera, lead upload) and the session's
// records, with the lead-assisted manual path. Every check happens on the server.
export default function VerifyPanel({ sessionId, onClose, onChanged }) {
  const decoderId = `sltc-decoder-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  const [data, setData] = useState(null)
  const [mode, setMode] = useState('idle')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [filter, setFilter] = useState({ search: '', status: 'all' })
  const [manual, setManual] = useState(null)
  const [busy, setBusy] = useState(false)
  const gate = useRef(createScanGate())

  async function load() {
    try {
      setData(await portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/records/`))
    } catch (loadError) {
      setError(loadError.message || 'Records could not be loaded.')
    }
  }
  useEffect(() => { load() }, [sessionId]) // eslint-disable-line react-hooks/exhaustive-deps

  function show(body, fallback) {
    setResult({ ...describeScanResult(body, fallback), participant: body?.participant, attendance: body?.attendance })
  }

  async function verify(payload, method) {
    try {
      const body = await portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/scan/`, { method: 'POST', body: JSON.stringify({ credential: payload, method }) })
      show(body)
      onChanged?.()
    } catch (scanError) {
      show(scanError.data, scanError.message)
    }
    await load()
  }

  function onDecode(text) {
    if (!isPassPayload(text)) {
      if (gate.current.tryAccept(`other:${text}`)) {
        show({ result: 'invalid', detail: 'This QR code is not an SLTC personal attendance pass.' })
        gate.current.release()
      }
      return
    }
    if (!gate.current.tryAccept(text)) return
    verify(text, 'camera').finally(() => gate.current.release())
  }

  async function onUpload(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setMode('idle')
    const problem = await validateQrImage(file)
    if (problem) return show({ result: 'invalid', detail: problem })
    let decoded = ''
    try {
      decoded = await decodeQrImage(file, decoderId)
    } catch {
      return show({ result: 'invalid', detail: 'No readable QR code was found in this image. Try a sharper, well-lit picture.' })
    }
    if (!isPassPayload(decoded)) return show({ result: 'invalid', detail: 'This QR code is not an SLTC personal attendance pass.' })
    await verify(decoded, 'upload')
  }

  async function submitManual(event) {
    event.preventDefault()
    if (!manual.reason.trim()) return setError('Give a reason for marking attendance by hand.')
    setBusy(true)
    setError('')
    try {
      const body = await portalApi(`/api/bootcamp-attendance-sessions/${sessionId}/manual/`, {
        method: 'POST', body: JSON.stringify({ registration: manual.row.registration_id, status: manual.status, reason: manual.reason.trim() }),
      })
      show(body)
      setManual(null)
      onChanged?.()
    } catch (manualError) {
      if (manualError.data?.result) { show(manualError.data); setManual(null) } else setError(manualError.message || 'Attendance could not be saved.')
    } finally {
      setBusy(false)
    }
    await load()
  }

  const rows = useMemo(() => (data?.participants || []).filter((row) => {
    if (row.registration_status !== 'approved') return false
    const query = filter.search.trim().toLowerCase()
    const present = row.attendance?.status === 'present'
    if (filter.status === 'present' && !present) return false
    if (filter.status === 'absent' && present) return false
    return !query || [row.name, row.username, row.college_id, row.department].some((value) => String(value || '').toLowerCase().includes(query))
  }), [data, filter])

  const session = data?.session
  return (
    <div className="ep-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="ep-modal wide" role="dialog" aria-modal="true" aria-label="Verify attendance">
        <div className="ep-modal-head">
          <div>
            <span className="portal-kicker">VERIFY ATTENDANCE</span>
            <h2>{session?.title || 'Session'}</h2>
            {session && <p className="ep-small">{session.summary.present} of {session.summary.total_registered} verified · {session.summary.joined} joined{session.quiz.required ? ` · ${session.summary.quiz_passed} passed the quiz` : ''}</p>}
          </div>
          <button type="button" className="ep-icon-button" onClick={onClose} aria-label="Close"><X size={17} /></button>
        </div>
        {session?.status === 'closed' && <div className="ep-alert warning"><span>This session is closed: passes cannot be verified, but you can still correct records by hand.</span></div>}
        <div className="ep-actions">
          {mode === 'camera'
            ? <button type="button" className="portal-secondary-button" onClick={() => setMode('idle')}><CameraOff size={15} /> Stop camera</button>
            : <button type="button" className="portal-primary-button" disabled={session?.status !== 'open'} onClick={() => { gate.current.reset(); setMode('camera') }}><Camera size={15} /> Scan with camera</button>}
          <label className={`portal-secondary-button${session?.status !== 'open' ? ' disabled' : ''}`} style={{ position: 'relative', overflow: 'hidden', cursor: 'pointer' }}>
            <ImageUp size={15} /> Upload pass image
            <input type="file" accept="image/png,image/jpeg,image/webp" disabled={session?.status !== 'open'} onChange={onUpload} style={{ position: 'absolute', inset: 0, opacity: 0, cursor: 'pointer' }} />
          </label>
          <button type="button" className="portal-secondary-button" onClick={() => downloadFromApi(`/api/bootcamp-attendance-sessions/${sessionId}/export/`, `attendance-session-${sessionId}.csv`).catch((exportError) => setError(exportError.message))}><Download size={15} /> Export CSV</button>
        </div>
        <div id={decoderId} className="attendance-hidden-decoder" />
        {mode === 'camera' && <QrCameraScanner onDecode={onDecode} hint="Hold the student's personal pass inside the frame." />}
        {result && (
          <div className={`ep-scan-result ${result.tone}`} role="status" aria-live="polite">
            <strong>{result.title}</strong>
            {result.participant && <span>{result.participant.name} · {result.participant.college_id || result.participant.username}</span>}
            {result.detail && <span>{result.detail}</span>}
            {result.attendance && <small>{result.attendance.method_label} · {dateTime(result.attendance.marked_at)}{result.attendance.marked_by ? ` · by ${result.attendance.marked_by}` : ''}</small>}
          </div>
        )}
        {error && <div className="ep-alert error" role="alert"><span>{error}</span><button type="button" onClick={() => setError('')}><X size={14} /></button></div>}

        <div className="ep-filters">
          <input type="search" placeholder="Search name, ID or department" value={filter.search} onChange={(event) => setFilter({ ...filter, search: event.target.value })} aria-label="Search participants" />
          <select value={filter.status} onChange={(event) => setFilter({ ...filter, status: event.target.value })} aria-label="Filter attendance">
            <option value="all">All participants</option><option value="present">Present</option><option value="absent">Not present</option>
          </select>
        </div>
        {!data && !error && <p className="ep-muted">Loading participants…</p>}
        {data && (rows.length ? (
          <div className="ep-table-wrap"><table className="ep-table">
            <thead><tr><th>Participant</th><th>Department</th><th>Pass</th><th>Quiz</th><th>Attendance</th><th>Action</th></tr></thead>
            <tbody>{rows.map((row) => (
              <tr key={row.registration_id}>
                <td><strong>{row.name}</strong><small>{row.college_id || row.username}</small></td>
                <td>{row.department || '—'}</td>
                <td><StatusBadge className="ep-badge" status={row.pass_status} label={PASS_LABELS[row.pass_status]} /></td>
                <td>{row.quiz ? <StatusBadge className="ep-badge" status={row.quiz.passed ? 'passed' : 'failed'} label={`${row.quiz.percentage}%`} /> : '—'}</td>
                <td>{row.attendance ? <><StatusBadge className="ep-badge" status={row.attendance.status} /><small>{row.attendance.method_label} · {dateTime(row.attendance.marked_at)}</small>{row.attendance.reason && <small>Reason: {row.attendance.reason}</small>}</> : <StatusBadge className="ep-badge" status="not_marked" />}</td>
                <td><button type="button" className="portal-small-button" onClick={() => setManual({ row, status: row.attendance?.status === 'present' ? 'absent' : 'present', reason: '' })}><UserCheck size={13} /> {row.attendance ? 'Correct' : 'Mark manually'}</button></td>
              </tr>
            ))}</tbody>
          </table></div>
        ) : <div className="portal-empty"><strong>No participants match</strong><p>Approved registrations for this bootcamp appear here.</p></div>)}

        {manual && (
          <form className="ep-question" onSubmit={submitManual}>
            <strong style={{ color: '#102a52' }}>{manual.row.attendance ? 'Correct attendance' : 'Mark attendance manually'} — {manual.row.name}</strong>
            <div className="ep-options">
              {['present', 'absent'].map((value) => <label key={value}><input type="radio" name="manual-status" checked={manual.status === value} onChange={() => setManual({ ...manual, status: value })} />{value === 'present' ? 'Present' : 'Absent'}</label>)}
            </div>
            <label className="ep-field">Reason (recorded in the audit log)<input value={manual.reason} maxLength={500} placeholder="e.g. Phone battery died; verified in person" onChange={(event) => setManual({ ...manual, reason: event.target.value })} /></label>
            <div className="ep-actions" style={{ justifyContent: 'flex-end' }}>
              <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => setManual(null)}>Cancel</button>
              <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
            </div>
          </form>
        )}
      </section>
    </div>
  )
}
