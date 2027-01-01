import { useEffect, useState } from 'react'
import { BadgeCheck, CircleAlert, Search, ShieldX } from 'lucide-react'
import '../../verifyCertificate.css'

// Public page opened by the QR code on a certificate: /verify-certificate/<certificate ID>.
// /verify-certificate on its own lets anyone type the ID printed on a certificate.
// It reads the public verification API, which returns only what the certificate itself prints.

const ID_PATTERN = /^[A-Za-z0-9][A-Za-z0-9-]{3,39}$/

function readableDate(value) {
  if (!value) return ''
  const date = new Date(`${String(value).slice(0, 10)}T00:00:00`)
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })
}

function issuerLine(data) {
  return [data?.department, data?.college, data?.place].filter(Boolean).join(', ')
}

function CheckAnother({ initial = '' }) {
  const [value, setValue] = useState(initial)
  const clean = value.trim()
  const valid = ID_PATTERN.test(clean)
  const submit = (event) => {
    event.preventDefault()
    if (valid) window.location.assign(`/verify-certificate/${encodeURIComponent(clean)}`)
  }
  return (
    <form className="verify-form" onSubmit={submit}>
      <label htmlFor="verify-id">Check a certificate ID</label>
      <div>
        <input id="verify-id" value={value} onChange={(event) => setValue(event.target.value)} placeholder="e.g. SLTC-202701-AB12CD34" autoComplete="off" spellCheck="false" maxLength={60} />
        <button type="submit" disabled={!valid}><Search size={16} aria-hidden="true" /> Verify</button>
      </div>
      <small>{clean && !valid ? 'Use the ID exactly as printed: letters, numbers and hyphens.' : 'The ID is printed on every SLTC certificate, near the QR code.'}</small>
    </form>
  )
}

export default function VerifyCertificatePage({ certificateId = '' }) {
  const [state, setState] = useState({ loading: Boolean(certificateId), data: null, error: '' })

  useEffect(() => {
    document.title = 'Verify certificate · SLTC'
    if (!certificateId) return undefined
    let cancelled = false
    setState({ loading: true, data: null, error: '' })
    fetch(`/api/certificates/verify/${encodeURIComponent(certificateId)}/`, { credentials: 'omit' })
      .then((response) => {
        if (!response.ok) throw new Error('The verification service is unavailable right now. Please try again later.')
        return response.json()
      })
      .then((data) => { if (!cancelled) setState({ loading: false, data, error: '' }) })
      .catch((error) => { if (!cancelled) setState({ loading: false, data: null, error: error.message || 'Verification failed.' }) })
    return () => { cancelled = true }
  }, [certificateId])

  const { loading, data, error } = state
  const status = data?.status
  const verified = data?.verified === true && status === 'published'

  let body
  if (!certificateId) {
    body = (
      <section className="verify-result">
        <h1>Verify an SLTC certificate</h1>
        <p>Scan the QR code on the certificate, or type its certificate ID below.</p>
      </section>
    )
  } else if (loading) {
    body = <p className="verify-loading">Checking certificate {certificateId}…</p>
  } else if (error) {
    body = (
      <section className="verify-result is-error">
        <CircleAlert size={34} aria-hidden="true" />
        <h1>Could not check this certificate</h1>
        <p>{error}</p>
      </section>
    )
  } else if (verified) {
    body = (
      <section className="verify-result is-valid">
        <BadgeCheck size={38} aria-hidden="true" />
        <span className="verify-status">Verified · genuine certificate</span>
        <h1>{data.recipient_name}</h1>
        <p className="verify-lead">holds a valid certificate issued by {data.organization}.</p>
        <dl className="verify-details">
          <div><dt>Certificate</dt><dd>{data.certificate_title}</dd></div>
          <div><dt>{data.event_type || 'Event'}</dt><dd>{data.event_name}</dd></div>
          {data.certificate_category && <div><dt>Type</dt><dd>{data.certificate_category}</dd></div>}
          {data.award_position && <div><dt>Award</dt><dd>{data.award_position}</dd></div>}
          <div><dt>Issued on</dt><dd>{readableDate(data.issue_date)}</dd></div>
          <div><dt>Status</dt><dd className="verify-ok">Valid</dd></div>
          <div className="is-wide"><dt>College</dt><dd>{data.college}{data.place ? `, ${data.place}` : ''}</dd></div>
          {data.department && <div className="is-wide"><dt>Department</dt><dd>{data.department}</dd></div>}
          <div className="is-wide"><dt>Certificate ID</dt><dd><code>{data.certificate_id}</code></dd></div>
        </dl>
      </section>
    )
  } else if (status === 'revoked') {
    body = (
      <section className="verify-result is-invalid">
        <ShieldX size={36} aria-hidden="true" />
        <span className="verify-status">Revoked</span>
        <h1>This certificate has been revoked</h1>
        <p>Certificate <code>{data.certificate_id}</code> was issued by {data.organization} but is no longer valid{data.revoked_at ? ` (revoked on ${readableDate(data.revoked_at)})` : ''}.</p>
        {data.revoked_reason && <p className="verify-reason"><strong>Reason:</strong> {data.revoked_reason}</p>}
      </section>
    )
  } else if (status === 'malformed') {
    body = (
      <section className="verify-result is-invalid">
        <CircleAlert size={34} aria-hidden="true" />
        <span className="verify-status">Not a certificate ID</span>
        <h1>This does not look like an SLTC certificate ID</h1>
        <p>Certificate IDs contain only letters, numbers and hyphens (for example <code>SLTC-202701-AB12CD34</code>). Check the ID printed on the certificate.</p>
      </section>
    )
  } else {
    body = (
      <section className="verify-result is-invalid">
        <ShieldX size={36} aria-hidden="true" />
        <span className="verify-status">Not verified</span>
        <h1>No valid certificate found</h1>
        <p>There is no published SLTC certificate with the ID <code>{certificateId}</code>. Check the ID printed on the certificate; if it matches exactly, the certificate is not genuine.</p>
      </section>
    )
  }

  return (
    <main className="verify-page">
      <div className="verify-card" aria-live="polite">
        <header className="verify-brand">
          <img src="/assets/sltc-primary-logo.png" alt="SLTC — Student-Led Tech Community" />
          <span>Certificate verification</span>
        </header>
        {body}
        {!loading && <CheckAnother key={certificateId} initial={verified ? '' : certificateId} />}
        <footer className="verify-footer">
          <span>Student-Led Tech Community · {issuerLine(data) || 'Gouthami Institute of Technology and Management for Women, Proddatur'}</span>
          <a href="/">Visit SLTC</a>
        </footer>
      </div>
    </main>
  )
}
