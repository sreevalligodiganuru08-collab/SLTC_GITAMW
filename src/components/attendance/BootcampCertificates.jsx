import { useCallback, useEffect, useMemo, useState } from 'react'
import { portalApi } from '../../lib/portalApi.js'
import CertificateWorkspace from '../CertificateWorkspace.jsx'
import StatusBadge from '../StatusBadge.jsx'

function localDay(value) {
  if (!value) return ''
  const day = new Date(value)
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`
}

// Bootcamp certificates: who is eligible from verified attendance (and why not), the
// lead's attendance rule, and the certificate studio limited to eligible students.
export default function BootcampCertificates({ bootcamp, onChanged }) {
  const [data, setData] = useState(null)
  const [certificates, setCertificates] = useState([])
  const [rule, setRule] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const load = useCallback(async () => {
    try {
      const [eligibility, issued] = await Promise.all([
        portalApi(`/api/bootcamps/${bootcamp.id}/certificate-eligibility/`),
        portalApi(`/api/certificates/?bootcamp=${bootcamp.id}`),
      ])
      setData(eligibility)
      setCertificates(issued)
      setRule(eligibility.min_sessions_for_certificate ? String(eligibility.min_sessions_for_certificate) : '')
      setError('')
    } catch (loadError) {
      setError(loadError.message || 'Certificate eligibility could not be loaded.')
    }
  }, [bootcamp.id])
  useEffect(() => { load() }, [load])

  async function saveRule(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const next = await portalApi(`/api/bootcamps/${bootcamp.id}/certificate-eligibility/`, {
        method: 'PATCH', body: JSON.stringify({ min_sessions_for_certificate: rule ? Number(rule) : null }),
      })
      setData(next)
      setNotice('Certificate rule saved.')
    } catch (saveError) {
      setError(saveError.message || 'The rule could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  // Only eligible students without a certificate are offered in the studio.
  const students = useMemo(() => (data?.eligible || [])
    .filter((row) => !row.certificate)
    .map((row) => ({ id: row.user_id, full_name: row.name, username: row.college_id || row.username, email: row.email })), [data])

  if (!data) return error ? <div className="ep-alert error" role="alert"><span>{error}</span></div> : <div className="ep-section"><p className="ep-muted">Loading certificate eligibility…</p></div>

  return (
    <div className="ep-stack">
      <section className="ep-section">
        <div className="ep-head">
          <div>
            <span className="portal-kicker">CERTIFICATE ELIGIBILITY</span>
            <h3>Verified attendance decides eligibility</h3>
            <p className="ep-small">{data.counted_sessions} session{data.counted_sessions === 1 ? '' : 's'} count toward the certificate · {data.required_sessions} required</p>
          </div>
          {!bootcamp.certificate_available && <StatusBadge className="ep-badge" status="disabled" label="Certificates disabled" />}
        </div>
        {(error || notice) && <div className={`ep-alert ${error ? 'error' : 'success'}`} role="status"><span>{error || notice}</span></div>}
        <form className="ep-actions" onSubmit={saveRule}>
          <label className="ep-field" style={{ flex: '0 1 320px' }}>Sessions required (leave empty for all)
            <input type="number" min={1} max={500} value={rule} onChange={(event) => setRule(event.target.value)} placeholder={`All ${data.counted_sessions}`} />
          </label>
          <button type="submit" className="portal-secondary-button" disabled={busy} style={{ alignSelf: 'end' }}>Save rule</button>
        </form>
        <div className="ep-stats">
          <article className="ep-stat gold"><span>Eligible</span><strong>{data.eligible.length}</strong></article>
          <article className="ep-stat"><span>Not eligible</span><strong>{data.ineligible.length}</strong></article>
          <article className="ep-stat"><span>Certificates issued</span><strong>{data.eligible.filter((row) => row.certificate).length}</strong></article>
        </div>
        <div className="ep-grid-2">
          <div className="ep-stack">
            <h4 style={{ margin: 0, color: '#102a52' }}>Eligible students</h4>
            {data.eligible.length ? (
              <div className="ep-table-wrap"><table className="ep-table">
                <thead><tr><th>Student</th><th>Attended</th><th>Certificate</th></tr></thead>
                <tbody>{data.eligible.map((row) => (
                  <tr key={row.registration_id}>
                    <td><strong>{row.name}</strong><small>{row.college_id || row.username}</small></td>
                    <td>{row.attended_sessions}/{row.required_sessions}</td>
                    <td>{row.certificate ? <StatusBadge className="ep-badge" status={row.certificate.status === 'published' ? 'issued' : row.certificate.status} label={row.certificate.status === 'published' ? 'Issued' : undefined} /> : <StatusBadge className="ep-badge" status="not_issued" />}</td>
                  </tr>
                ))}</tbody>
              </table></div>
            ) : <p className="ep-muted">No student meets the attendance requirement yet.</p>}
          </div>
          <div className="ep-stack">
            <h4 style={{ margin: 0, color: '#102a52' }}>Not eligible</h4>
            {data.ineligible.length ? (
              <div className="ep-table-wrap"><table className="ep-table">
                <thead><tr><th>Student</th><th>Reason</th></tr></thead>
                <tbody>{data.ineligible.map((row) => (
                  <tr key={row.registration_id}><td><strong>{row.name}</strong><small>{row.college_id || row.username}</small></td><td>{row.reason}</td></tr>
                ))}</tbody>
              </table></div>
            ) : <p className="ep-muted">Everyone registered is eligible.</p>}
          </div>
        </div>
      </section>

      {bootcamp.certificate_available ? (
        <CertificateWorkspace
          key={bootcamp.id}
          isLead
          students={students}
          initialCertificates={certificates}
          onReload={() => { load(); onChanged?.() }}
          eventScope={{ payload: { bootcamp_id: bootcamp.id }, query: `?bootcamp=${bootcamp.id}`, eventName: bootcamp.title, startDate: localDay(bootcamp.starts_at), endDate: localDay(bootcamp.ends_at), lockRecipients: true }}
        />
      ) : <div className="portal-empty"><strong>Certificates are turned off for this bootcamp</strong><p>Enable “Certificate available” in the bootcamp details to issue certificates.</p></div>}
    </div>
  )
}
