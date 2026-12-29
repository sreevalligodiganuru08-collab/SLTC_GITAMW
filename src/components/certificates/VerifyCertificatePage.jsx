import { useEffect, useState } from 'react'
import { BadgeCheck, CircleAlert, ShieldX } from 'lucide-react'
import '../../verifyCertificate.css'

// Public page opened by the QR code on a certificate: /verify-certificate/<certificate ID>.
// It reads the public verification API, which returns only what the certificate itself prints.

function readableDate(value) {
  if (!value) return ''
  const date = new Date(`${String(value).slice(0, 10)}T00:00:00`)
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })
}

export default function VerifyCertificatePage({ certificateId }) {
  const [state, setState] = useState({ loading: true, data: null, error: '' })

  useEffect(() => {
    let cancelled = false
    document.title = 'Verify certificate · SLTC'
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
  const verified = data?.verified === true
  const revoked = data?.status === 'revoked'

  return (
    <main className="verify-page">
      <div className="verify-card" aria-live="polite">
        <header className="verify-brand">
          <img src="/assets/sltc-primary-logo.png" alt="SLTC — Student-Led Tech Community" />
          <span>Certificate verification</span>
        </header>

        {loading ? (
          <p className="verify-loading">Checking certificate {certificateId}…</p>
        ) : error ? (
          <section className="verify-result is-error">
            <CircleAlert size={34} aria-hidden="true" />
            <h1>Could not check this certificate</h1>
            <p>{error}</p>
          </section>
        ) : verified ? (
          <section className="verify-result is-valid">
            <BadgeCheck size={38} aria-hidden="true" />
            <span className="verify-status">Verified</span>
            <h1>{data.recipient_name}</h1>
            <p className="verify-lead">holds a genuine certificate issued by {data.organization}.</p>
            <dl className="verify-details">
              <div><dt>Certificate</dt><dd>{data.certificate_title}</dd></div>
              <div><dt>{data.event_type || 'Event'}</dt><dd>{data.event_name}</dd></div>
              {data.certificate_category && <div><dt>Category</dt><dd>{data.certificate_category}</dd></div>}
              {data.award_position && <div><dt>Award</dt><dd>{data.award_position}</dd></div>}
              <div><dt>Issued on</dt><dd>{readableDate(data.issue_date)}</dd></div>
              <div><dt>Issued by</dt><dd>{data.organization}</dd></div>
              <div className="is-wide"><dt>Certificate ID</dt><dd><code>{data.certificate_id}</code></dd></div>
            </dl>
          </section>
        ) : (
          <section className="verify-result is-invalid">
            <ShieldX size={36} aria-hidden="true" />
            <span className="verify-status">{revoked ? 'Revoked' : 'Not verified'}</span>
            <h1>{revoked ? 'This certificate has been revoked' : 'No valid certificate found'}</h1>
            <p>
              {revoked
                ? `Certificate ${data.certificate_id} was issued by ${data.organization} but is no longer valid.`
                : `There is no published SLTC certificate with the ID ${certificateId}. Check the ID printed on the certificate.`}
            </p>
            {revoked && data.revoked_reason && <p className="verify-reason"><strong>Reason:</strong> {data.revoked_reason}</p>}
          </section>
        )}

        <footer className="verify-footer">
          <span>Student-Led Tech Community · Gouthami Institute of Technology and Management for Women</span>
          <a href="/">Visit SLTC</a>
        </footer>
      </div>
    </main>
  )
}
