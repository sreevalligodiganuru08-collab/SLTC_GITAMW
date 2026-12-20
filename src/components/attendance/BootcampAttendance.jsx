import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import {
  Camera,
  CheckCircle2,
  Download,
  ImageUp,
  Lock,
  LockOpen,
  Plus,
  Search,
  ShieldAlert,
  TriangleAlert,
  X,
  XCircle,
} from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import {
  attendancePercentage,
  createScanGate,
  describeScanResult,
  isAttendancePayload,
  validateQrImage,
} from '../../lib/attendanceQr.js'
import QrCameraScanner, { cameraUnavailableReason } from './QrCameraScanner.jsx'
import '../../attendance.css'

const METHOD_LABELS = { camera: 'QR camera', upload: 'QR upload', manual: 'Manual' }
const RESULT_ICONS = { success: CheckCircle2, warning: TriangleAlert, error: XCircle }

function formatDateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? '—'
    : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

function formatDay(value) {
  if (!value) return ''
  const date = new Date(`${value}T00:00:00`)
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

function today() {
  const now = new Date()
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset())
  return now.toISOString().slice(0, 10)
}

function participantState(row) {
  if (row.registration_status !== 'approved') return 'pending'
  return row.attendance?.status === 'present' ? 'present' : 'absent'
}

export default function BootcampAttendance({ onAttendanceChange }) {
  const decoderId = `sltc-qr-upload-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  const [bootcamps, setBootcamps] = useState(null)
  const [bootcampId, setBootcampId] = useState('')
  const [sessions, setSessions] = useState([])
  const [sessionId, setSessionId] = useState('')
  const [records, setRecords] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [mode, setMode] = useState('idle')
  const [result, setResult] = useState(null)
  const [upload, setUpload] = useState({ preview: '', error: '', busy: false })
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const [showNewSession, setShowNewSession] = useState(false)
  const [newSession, setNewSession] = useState({ title: '', session_date: today(), description: '' })
  const [correction, setCorrection] = useState(null)
  const [sound, setSound] = useState(true)
  const gateRef = useRef(createScanGate())
  const audioRef = useRef(null)
  const sessionRef = useRef('')

  const session = sessions.find((item) => String(item.id) === String(sessionId)) || null
  const summary = records?.session?.summary || session?.summary
  sessionRef.current = sessionId

  const loadSessions = useCallback(async (id, keepSession) => {
    if (!id) return
    const rows = await portalApi(`/api/bootcamps/${id}/attendance-sessions/`)
    setSessions(rows)
    setSessionId((current) => {
      if (keepSession && rows.some((item) => String(item.id) === String(current))) return current
      const open = rows.find((item) => item.status === 'open')
      return String((open || rows[rows.length - 1])?.id || '')
    })
  }, [])

  const loadRecords = useCallback(async (id) => {
    if (!id) {
      setRecords(null)
      return
    }
    const data = await portalApi(`/api/bootcamp-attendance-sessions/${id}/records/`)
    if (String(sessionRef.current) === String(id)) {
      setRecords(data)
      setSessions((current) => current.map((item) => (item.id === data.session.id ? data.session : item)))
    }
  }, [])

  useEffect(() => {
    portalApi('/api/bootcamp-attendance/bootcamps/')
      .then((rows) => {
        setBootcamps(rows)
        if (rows.length) setBootcampId(String(rows[0].id))
      })
      .catch((loadError) => {
        setBootcamps([])
        setError(loadError.message || 'Attendance could not be loaded.')
      })
  }, [])

  useEffect(() => {
    setSessions([])
    setSessionId('')
    setRecords(null)
    loadSessions(bootcampId).catch((loadError) => setError(loadError.message))
  }, [bootcampId, loadSessions])

  useEffect(() => {
    setMode('idle')
    setResult(null)
    gateRef.current.reset()
    loadRecords(sessionId).catch((loadError) => setError(loadError.message))
  }, [sessionId, loadRecords])

  // Turn the camera off when the browser tab is hidden.
  useEffect(() => {
    const onVisibility = () => {
      if (document.hidden) setMode('idle')
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => document.removeEventListener('visibilitychange', onVisibility)
  }, [])

  // The dashboard's overall attendance column changes after a scan. Refresh it once,
  // shortly after scanning pauses, rather than reloading the whole portal per scan.
  const refreshTimerRef = useRef(null)
  const onChangeRef = useRef(onAttendanceChange)
  onChangeRef.current = onAttendanceChange
  function scheduleParentRefresh() {
    clearTimeout(refreshTimerRef.current)
    refreshTimerRef.current = setTimeout(() => {
      refreshTimerRef.current = null
      onChangeRef.current?.()
    }, 3000)
  }

  useEffect(() => () => {
    audioRef.current?.close?.()
    if (refreshTimerRef.current) {
      clearTimeout(refreshTimerRef.current)
      onChangeRef.current?.()
    }
  }, [])

  useEffect(() => () => {
    if (upload.preview) URL.revokeObjectURL(upload.preview)
  }, [upload.preview])

  function beep(tone) {
    if (!sound) return
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext
      if (!AudioContextClass) return
      audioRef.current = audioRef.current || new AudioContextClass()
      const context = audioRef.current
      const oscillator = context.createOscillator()
      const gain = context.createGain()
      oscillator.frequency.value = tone === 'success' ? 880 : tone === 'warning' ? 520 : 220
      gain.gain.value = 0.05
      oscillator.connect(gain).connect(context.destination)
      oscillator.start()
      oscillator.stop(context.currentTime + 0.15)
    } catch {
      // Sound is optional.
    }
  }

  function showResult(body, fallback) {
    const view = describeScanResult(body, fallback)
    setResult({
      ...view,
      participant: body?.participant || null,
      bootcamp: body?.bootcamp || null,
      attendance: body?.attendance || null,
      at: new Date().toISOString(),
    })
    beep(view.tone)
  }

  // Camera scans and image uploads both end here, and both use the one backend check.
  async function submitCredential(payload, method) {
    const id = sessionRef.current
    try {
      const body = await portalApi(`/api/bootcamp-attendance-sessions/${id}/scan/`, {
        method: 'POST',
        body: JSON.stringify({ credential: payload, method }),
      })
      showResult(body)
      scheduleParentRefresh()
    } catch (scanError) {
      showResult(scanError.data, scanError.message)
    }
    await loadRecords(id).catch(() => {})
  }

  // QrCameraScanner keeps a ref to the latest version of this function.
  function handleDecode(text) {
    const gate = gateRef.current
    if (!isAttendancePayload(text)) {
      if (gate.tryAccept(`other:${text}`)) {
        showResult({ result: 'invalid', detail: 'This QR code is not an SLTC attendance pass.' })
        gate.release()
      }
      return
    }
    if (!gate.tryAccept(text)) return
    submitCredential(text, 'camera').finally(() => gate.release())
  }

  async function handleUpload(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setMode('idle')
    if (upload.preview) URL.revokeObjectURL(upload.preview)
    const problem = await validateQrImage(file)
    if (problem) {
      setUpload({ preview: '', error: problem, busy: false })
      return
    }
    setUpload({ preview: URL.createObjectURL(file), error: '', busy: true })
    let decoded = ''
    try {
      const { Html5Qrcode, Html5QrcodeSupportedFormats } = await import('html5-qrcode')
      const decoder = new Html5Qrcode(decoderId, {
        verbose: false,
        formatsToSupport: [Html5QrcodeSupportedFormats.QR_CODE],
      })
      try {
        decoded = await decoder.scanFile(file, false)
      } finally {
        try { decoder.clear() } catch { /* nothing rendered */ }
      }
    } catch {
      setUpload((current) => ({ ...current, busy: false, error: 'No readable QR code was found in this image. Try a sharper, well-lit picture.' }))
      return
    }
    if (!isAttendancePayload(decoded)) {
      setUpload((current) => ({ ...current, busy: false }))
      showResult({ result: 'invalid', detail: 'This QR code is not an SLTC attendance pass.' })
      return
    }
    await submitCredential(decoded, 'upload')
    setUpload((current) => ({ ...current, busy: false }))
  }

  async function createSession(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const created = await portalApi(`/api/bootcamps/${bootcampId}/attendance-sessions/`, {
        method: 'POST',
        body: JSON.stringify(newSession),
      })
      setShowNewSession(false)
      setNewSession({ title: '', session_date: today(), description: '' })
      await loadSessions(bootcampId, true)
      setSessionId(String(created.id))
      setNotice(`Session "${created.title}" created and open for scanning.`)
    } catch (createError) {
      setError(createError.message || 'The session could not be created.')
    } finally {
      setBusy(false)
    }
  }

  async function toggleSession() {
    if (!session) return
    const next = session.status === 'open' ? 'closed' : 'open'
    if (next === 'closed' && !window.confirm(`Close "${session.title}"? New scans will be refused until it is reopened.`)) return
    setBusy(true)
    setError('')
    try {
      await portalApi(`/api/bootcamp-attendance-sessions/${session.id}/`, {
        method: 'PATCH',
        body: JSON.stringify({ status: next }),
      })
      if (next === 'closed') setMode('idle')
      await loadSessions(bootcampId, true)
      await loadRecords(session.id)
      setNotice(next === 'closed' ? 'Session closed.' : 'Session reopened for scanning.')
    } catch (toggleError) {
      setError(toggleError.message)
    } finally {
      setBusy(false)
    }
  }

  async function exportCsv() {
    if (!session) return
    setError('')
    try {
      const response = await fetch(`/api/bootcamp-attendance-sessions/${session.id}/export/`, { credentials: 'include' })
      if (!response.ok) throw new Error(`Export failed (${response.status}).`)
      const blob = await response.blob()
      const disposition = response.headers.get('content-disposition') || ''
      const filename = /filename="([^"]+)"/.exec(disposition)?.[1] || `attendance-session-${session.id}.csv`
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    } catch (exportError) {
      setError(exportError.message || 'The attendance export failed.')
    }
  }

  async function submitCorrection(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const body = await portalApi(`/api/bootcamp-attendance-sessions/${session.id}/manual/`, {
        method: 'POST',
        body: JSON.stringify({
          registration: correction.row.registration_id,
          status: correction.status,
          reason: correction.reason,
        }),
      })
      setCorrection(null)
      setNotice(`${body.participant?.name || 'Participant'}: ${body.detail}`)
      scheduleParentRefresh()
    } catch (correctionError) {
      setError(correctionError.message)
    } finally {
      setBusy(false)
      await loadRecords(session.id).catch(() => {})
    }
  }

  async function credentialAction(row, action) {
    const question = action === 'revoke'
      ? `Revoke ${row.name}'s QR pass? It will stop working immediately.`
      : `Issue a new QR pass for ${row.name}? Their current pass will stop working.`
    if (!window.confirm(question)) return
    setBusy(true)
    setError('')
    try {
      await portalApi(`/api/bootcamp-registrations/${row.registration_id}/attendance-credential/`, {
        method: 'POST',
        body: JSON.stringify({ action }),
      })
      setNotice(action === 'revoke' ? `${row.name}'s pass was revoked.` : `A new pass was issued to ${row.name}.`)
      await loadRecords(session.id)
    } catch (credentialError) {
      setError(credentialError.message)
    } finally {
      setBusy(false)
    }
  }

  const rows = useMemo(() => {
    const query = search.trim().toLowerCase()
    return (records?.participants || []).filter((row) => {
      const state = participantState(row)
      if (filter !== 'all' && state !== filter) return false
      if (!query) return true
      return [row.name, row.username, row.college_id, row.department, row.year_of_study, row.email]
        .some((value) => String(value || '').toLowerCase().includes(query))
    })
  }, [records, search, filter])

  if (bootcamps === null) return <div className="attendance-panel"><p className="attendance-muted">Loading attendance…</p></div>

  if (!bootcamps.length) {
    return (
      <div className="attendance-panel">
        <span className="bootcamp-eyebrow">QR ATTENDANCE</span>
        <h3>No bootcamps to manage</h3>
        <p className="attendance-muted">You can take attendance for bootcamps you created. {error}</p>
      </div>
    )
  }

  const cameraProblem = cameraUnavailableReason()
  const isOpen = session?.status === 'open'
  const ResultIcon = result ? RESULT_ICONS[result.tone] : null

  return (
    <div className="attendance-panel">
      <div className="attendance-heading">
        <div>
          <span className="bootcamp-eyebrow">QR ATTENDANCE</span>
          <h3>Session attendance</h3>
        </div>
        <div className="attendance-selectors">
          <label><span>Bootcamp</span>
            <select value={bootcampId} onChange={(event) => setBootcampId(event.target.value)}>
              {bootcamps.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select>
          </label>
          <label><span>Session</span>
            <select value={sessionId} onChange={(event) => setSessionId(event.target.value)} disabled={!sessions.length}>
              {!sessions.length && <option value="">No sessions yet</option>}
              {sessions.map((item) => <option key={item.id} value={item.id}>{item.title} · {formatDay(item.session_date)} · {item.status}</option>)}
            </select>
          </label>
          <button type="button" className="bootcamp-secondary" onClick={() => setShowNewSession((value) => !value)}><Plus size={14} /> New session</button>
        </div>
      </div>

      {(notice || error) && (
        <div className={`bootcamp-alert ${error ? 'error' : 'success'}`} role="status">
          <span>{error || notice}</span>
          <button type="button" onClick={() => { setError(''); setNotice('') }} aria-label="Dismiss"><X size={14} /></button>
        </div>
      )}

      {showNewSession && (
        <form className="attendance-new-session" onSubmit={createSession}>
          <label><span>Session name</span><input required maxLength={120} placeholder="Day 1 – Morning" value={newSession.title} onChange={(event) => setNewSession((current) => ({ ...current, title: event.target.value }))} /></label>
          <label><span>Date</span><input required type="date" value={newSession.session_date} onChange={(event) => setNewSession((current) => ({ ...current, session_date: event.target.value }))} /></label>
          <label className="attendance-wide"><span>Description (optional)</span><input value={newSession.description} onChange={(event) => setNewSession((current) => ({ ...current, description: event.target.value }))} /></label>
          <div className="bootcamp-form-actions"><button type="button" className="bootcamp-secondary" onClick={() => setShowNewSession(false)}>Cancel</button><button type="submit" className="bootcamp-primary" disabled={busy}>Create and open</button></div>
        </form>
      )}

      {!sessions.length && !showNewSession && (
        <p className="attendance-muted">Create a session for each day or slot of the bootcamp, then scan participants&apos; QR passes.</p>
      )}

      {session && (
        <>
          <div className="attendance-session-bar">
            <span className={`attendance-session-status ${session.status}`}>{isOpen ? <LockOpen size={14} /> : <Lock size={14} />} {isOpen ? 'Open for scanning' : 'Closed'}</span>
            <span className="attendance-muted">{formatDay(session.session_date)}{session.description ? ` · ${session.description}` : ''}</span>
          </div>

          <div className="bootcamp-metrics">
            <article><strong>{summary?.total_registered ?? 0}</strong><span>Registered (approved)</span></article>
            <article><strong>{summary?.present ?? 0}</strong><span>Present</span></article>
            <article><strong>{summary?.absent ?? 0}</strong><span>Absent</span></article>
            <article><strong>{attendancePercentage(summary?.present ?? 0, summary?.total_registered ?? 0)}%</strong><span>Attendance</span></article>
          </div>

          <div className="attendance-controls">
            {mode === 'camera'
              ? <button type="button" className="bootcamp-primary" onClick={() => setMode('idle')}><X size={15} /> Stop scanner</button>
              : <button type="button" className="bootcamp-primary" disabled={!isOpen || Boolean(cameraProblem)} title={cameraProblem || undefined} onClick={() => { setResult(null); gateRef.current.reset(); setMode('camera') }}><Camera size={15} /> Start scanner</button>}
            <label className={`bootcamp-secondary attendance-upload ${!isOpen || upload.busy ? 'disabled' : ''}`}>
              <ImageUp size={15} /> {upload.busy ? 'Reading image…' : 'Upload QR image'}
              <input type="file" accept="image/png,image/jpeg,image/webp" disabled={!isOpen || upload.busy} onChange={handleUpload} />
            </label>
            <button type="button" className="bootcamp-secondary" disabled={busy} onClick={toggleSession}>{isOpen ? <><Lock size={15} /> Close session</> : <><LockOpen size={15} /> Reopen session</>}</button>
            <button type="button" className="bootcamp-secondary" onClick={exportCsv}><Download size={15} /> Export CSV</button>
            <label className="attendance-sound"><input type="checkbox" checked={sound} onChange={(event) => setSound(event.target.checked)} /> Sound</label>
          </div>
          {!isOpen && <p className="attendance-muted">This session is closed. Reopen it to scan; manual corrections remain available.</p>}
          {isOpen && cameraProblem && <p className="attendance-muted">{cameraProblem}</p>}

          <div className="attendance-scan-area">
            {mode === 'camera' && isOpen && <QrCameraScanner onDecode={handleDecode} />}
            {upload.preview && mode !== 'camera' && (
              <figure className="attendance-upload-preview">
                <img src={upload.preview} alt="Uploaded QR pass" />
                <button type="button" onClick={() => setUpload({ preview: '', error: '', busy: false })} aria-label="Remove image"><X size={14} /></button>
              </figure>
            )}
            {upload.error && <p className="attendance-scanner-error" role="alert"><ShieldAlert size={16} /> {upload.error}</p>}
            {result && (
              <div className={`attendance-result ${result.tone}`} role="status" aria-live="polite">
                {ResultIcon && <ResultIcon size={26} />}
                <div>
                  <strong>{result.title}</strong>
                  {result.participant && <p>{result.participant.name}{result.participant.college_id ? ` · ${result.participant.college_id}` : ''}</p>}
                  {result.bootcamp && <p>{result.bootcamp.title}</p>}
                  {result.attendance && <p>{result.result === 'already_marked' ? 'Originally marked' : 'Marked'} {formatDateTime(result.attendance.marked_at)}{result.attendance.marked_by ? ` by ${result.attendance.marked_by}` : ''}</p>}
                  {!result.participant && result.detail && <p>{result.detail}</p>}
                  {mode === 'camera' && <small>Ready for the next participant.</small>}
                </div>
              </div>
            )}
            <div id={decoderId} className="attendance-hidden-decoder" aria-hidden="true" />
          </div>

          <div className="bootcamp-toolbar">
            <label className="bootcamp-search"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search by name, ID, department or email" /></label>
            <select value={filter} onChange={(event) => setFilter(event.target.value)}>
              <option value="all">All participants</option><option value="present">Present</option><option value="absent">Absent</option><option value="pending">Pending approval</option>
            </select>
          </div>

          <div className="bootcamp-table-wrap">
            <table className="bootcamp-table">
              <thead><tr><th>Student</th><th>Registration</th><th>Status</th><th>Marked</th><th>Marked by</th><th>Method</th><th>Actions</th></tr></thead>
              <tbody>
                {rows.map((row) => {
                  const state = participantState(row)
                  return (
                    <tr key={row.registration_id}>
                      <td><strong>{row.name}</strong><small>{row.email}</small></td>
                      <td>{row.college_id || row.username}<small>{[row.department, row.year_of_study && `Year ${row.year_of_study}`].filter(Boolean).join(' · ') || '—'}</small></td>
                      <td><span className={`attendance-state ${state}`}>{state === 'pending' ? 'Pending approval' : state}</span>{row.credential_status === 'revoked' && <small>Pass revoked</small>}</td>
                      <td>{formatDateTime(row.attendance?.marked_at)}</td>
                      <td>{row.attendance?.marked_by || '—'}</td>
                      <td>{row.attendance ? METHOD_LABELS[row.attendance.method] || row.attendance.method : '—'}</td>
                      <td>
                        {state !== 'pending' && (
                          <div className="bootcamp-row-actions">
                            <button type="button" disabled={busy} onClick={() => setCorrection({ row, status: state === 'present' ? 'absent' : 'present', reason: '' })}>{row.attendance ? 'Correct' : 'Mark manually'}</button>
                            {row.credential_status === 'revoked'
                              ? <button type="button" disabled={busy} onClick={() => credentialAction(row, 'regenerate')}>Issue new pass</button>
                              : <button type="button" disabled={busy} onClick={() => credentialAction(row, row.credential_status === 'active' ? 'revoke' : 'regenerate')}>{row.credential_status === 'active' ? 'Revoke pass' : 'Issue pass'}</button>}
                          </div>
                        )}
                      </td>
                    </tr>
                  )
                })}
                {!rows.length && <tr><td colSpan={7} className="attendance-empty">{records ? 'No participants match.' : 'Loading participants…'}</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}

      {correction && (
        <div className="bootcamp-modal-backdrop" role="presentation" onMouseDown={() => setCorrection(null)}>
          <form className="bootcamp-modal" onMouseDown={(event) => event.stopPropagation()} onSubmit={submitCorrection}>
            <div className="bootcamp-modal-heading">
              <div><span className="bootcamp-eyebrow">{correction.row.attendance ? 'CORRECT ATTENDANCE' : 'MANUAL ATTENDANCE'}</span><h2>{correction.row.name}</h2></div>
              <button type="button" onClick={() => setCorrection(null)} aria-label="Close"><X size={18} /></button>
            </div>
            <p className="attendance-muted">{session?.title} · {formatDay(session?.session_date)}. This change is recorded with your name.</p>
            <label><span>Mark as</span>
              <select value={correction.status} onChange={(event) => setCorrection((current) => ({ ...current, status: event.target.value }))}>
                <option value="present">Present</option><option value="absent">Absent</option>
              </select>
            </label>
            <label><span>Reason{correction.row.attendance ? ' (required)' : ' (optional)'}</span>
              <textarea rows={3} maxLength={500} required={Boolean(correction.row.attendance)} placeholder={correction.row.attendance ? 'Why is this record being changed?' : 'For example: forgot their phone'} value={correction.reason} onChange={(event) => setCorrection((current) => ({ ...current, reason: event.target.value }))} />
            </label>
            <button className="bootcamp-primary" type="submit" disabled={busy}>Save</button>
          </form>
        </div>
      )}
    </div>
  )
}
