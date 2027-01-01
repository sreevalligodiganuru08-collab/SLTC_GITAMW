import { useMemo, useState } from 'react'
import { Award, CircleCheck, Circle, Download, Trash2 } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { COURSE_SIGNATORY_ROLES, defaultSignatories, signatoriesPayload, signatoryProblem } from '../../lib/certificateSignatories.js'
import SignatoryPicker from '../certificates/SignatoryPicker.jsx'
import DesignPicker, { ServerCertificatePreview, useCertificateDesigns } from '../certificates/DesignPicker.jsx'
import StatusBadge from '../StatusBadge.jsx'
import { EmptyPanel, ProgressBar, cohortLabel, dayLabel, jsonBody, percentLabel, useCourseAction, useCourseData } from './courseUtils.jsx'
import CertificateIdLink from '../certificates/CertificateIdLink.jsx'

const CERT_LABELS = { draft: 'Draft', published: 'Issued', revoked: 'Revoked' }

function todayInput() {
  const now = new Date()
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset())
  return now.toISOString().slice(0, 10)
}

/* ------------------------------------------------------------------ student */

function StudentCertificate({ course }) {
  const certificates = useCourseData(`/api/courses/${course.id}/certificates/`)
  const progress = useCourseData(`/api/courses/${course.id}/progress/`)
  if (certificates.loading || progress.loading) return <div className="portal-loading-inline">Loading certificate…</div>
  if (certificates.error) return <EmptyPanel title="Certificate unavailable" detail={certificates.error} />
  const certificate = (certificates.data || [])[0]
  const row = progress.data

  if (certificate) {
    return (
      <section className="course-certificate-card">
        <span className="course-certificate-seal"><Award size={30} /></span>
        <div>
          <span className="portal-kicker">COURSE COMPLETION CERTIFICATE</span>
          <h3>{certificate.title}</h3>
          <p>Awarded to <strong>{certificate.recipient_name}</strong> for completing <strong>{certificate.event_name}</strong>.</p>
          <dl className="course-mini-facts">
            <div><dt>Certificate ID</dt><dd><CertificateIdLink certificate={certificate} /></dd></div>
            <div><dt>Issued on</dt><dd>{dayLabel(certificate.issue_date)}</dd></div>
            {certificate.department && <div><dt>Branch</dt><dd>{certificate.department}</dd></div>}
          </dl>
          <div className="course-card-actions">
            <a className="portal-primary-button" href={certificate.download_url}><Download size={15} /> Download PDF</a>
          </div>
          <small className="course-muted">This certificate also appears under My Certificates.</small>
        </div>
      </section>
    )
  }

  const steps = row ? [
    [row.modules_total === 0 || row.modules_completed === row.modules_total, `Finish the curriculum (${row.modules_completed}/${row.modules_total} modules)`],
    [row.tests_total === 0 || row.tests_submitted === row.tests_total, `Attempt the online tests (${row.tests_submitted}/${row.tests_total})`],
    [row.tasks_total === 0 || row.tasks_submitted === row.tasks_total, `Submit the weekly tasks (${row.tasks_submitted}/${row.tasks_total})`],
    [row.feedback_submitted, 'Fill in the feedback form'],
  ] : []
  return (
    <section className="course-section">
      <div className="course-section-heading">
        <div><span className="portal-kicker">COURSE COMPLETION CERTIFICATE</span><h3>Not issued yet</h3><p>Your instructor issues certificates after reviewing your progress. Here is what counts:</p></div>
      </div>
      {row && <ProgressBar value={row.completion_percent} label="Course completion" />}
      <ul className="course-check-list course-check-list-large">
        {steps.map(([done, label]) => <li key={label} className={done ? 'is-done' : ''}>{done ? <CircleCheck size={18} /> : <Circle size={18} />} {label}</li>)}
      </ul>
    </section>
  )
}

/* ------------------------------------------------------------------ lead */

function LeadCertificates({ course, notify }) {
  const progress = useCourseData(`/api/courses/${course.id}/progress/`)
  const certificates = useCourseData(`/api/courses/${course.id}/certificates/`)
  const [busy, run] = useCourseAction(notify)
  const [selected, setSelected] = useState([])
  const [form, setForm] = useState(() => ({
    issue_date: todayInput(),
    achievement_statement: '',
    publish: true,
  }))
  const update = (key, value) => setForm((current) => ({ ...current, [key]: value }))
  const [signatories, setSignatories] = useState(() => defaultSignatories(COURSE_SIGNATORY_ROLES, { course_instructor: course.instructor_detail?.full_name || '' }))
  const [signatureUploading, setSignatureUploading] = useState(false)
  const [design, setDesign] = useState({ template: 'classic-gold' })
  const { designs, error: designsError } = useCertificateDesigns('course')

  const activeByStudent = useMemo(() => {
    const map = {}
    for (const certificate of certificates.data || []) {
      if (certificate.status !== 'revoked' || !map[certificate.recipient]) map[certificate.recipient] = certificate
    }
    return map
  }, [certificates.data])

  if (progress.loading || certificates.loading) return <div className="portal-loading-inline">Loading certificates…</div>
  if (progress.error || certificates.error) return <EmptyPanel title="Certificates unavailable" detail={progress.error || certificates.error} />

  const learners = progress.data.learners
  const eligible = learners.filter((row) => !activeByStudent[row.student.id] || activeByStudent[row.student.id].status === 'revoked')
  const toggle = (id) => setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]))
  const reload = () => { progress.reload({ quiet: true }); certificates.reload({ quiet: true }) }

  const generate = async (event) => {
    event.preventDefault()
    if (!selected.length) { notify.error('Select at least one learner.'); return }
    const signatureProblem = signatoryProblem(signatories)
    if (signatureProblem) { notify.error(signatureProblem); return }
    const action = form.publish ? 'generate and issue' : 'generate draft'
    if (!window.confirm(`${action[0].toUpperCase()}${action.slice(1)} certificates for ${selected.length} learner${selected.length === 1 ? '' : 's'}? They will also be marked as completed.`)) return
    const result = await run(() => portalApi(`/api/courses/${course.id}/certificates/`, { method: 'POST', ...jsonBody({ ...form, ...design, user_ids: selected, signatories: signatoriesPayload(signatories) }) }))
    if (!result.ok) return
    const { created, skipped } = result.result
    notify.success(`${created.length} certificate${created.length === 1 ? '' : 's'} ${form.publish ? 'issued' : 'created as drafts'}.${skipped.length ? ` Skipped ${skipped.join(', ')} (already has one).` : ''}`)
    setSelected([])
    reload()
  }
  const changeStatus = async (certificate, status) => {
    let body = { status }
    if (status === 'revoked') {
      const reason = window.prompt(`Revoke ${certificate.recipient_name}'s certificate? Enter a reason (shown on the verification record):`)
      if (reason === null) return
      body = { status, revoked_reason: reason }
    }
    const result = await run(() => portalApi(`/api/course-certificates/${certificate.id}/`, { method: 'PATCH', ...jsonBody(body) }), status === 'published' ? 'Certificate issued to the student.' : 'Certificate revoked.')
    if (result.ok) reload()
  }
  const remove = async (certificate) => {
    if (!window.confirm(`Delete the draft certificate for ${certificate.recipient_name}?`)) return
    const result = await run(() => portalApi(`/api/course-certificates/${certificate.id}/`, { method: 'DELETE' }), 'Draft certificate deleted.')
    if (result.ok) reload()
  }

  const list = certificates.data || []
  return (
    <div className="course-panel-stack">
      <form className="course-section" onSubmit={generate}>
        <div className="course-section-heading">
          <div><span className="portal-kicker">GENERATE CERTIFICATES</span><h3>Course completion certificates</h3><p>Select learners, check the details, and issue. Choose a design below; certificates appear in each student's My Certificates.</p></div>
        </div>
        {learners.length === 0 ? <EmptyPanel icon={Award} title="No eligible learners" detail="Learners appear here once students in the assigned branches and years confirm their details." /> : (
          <>
            <div className="course-row-actions course-select-actions">
              <button type="button" className="portal-small-button" onClick={() => setSelected(eligible.filter((row) => row.completion_percent === 100).map((row) => row.student.id))}>Select 100% complete</button>
              <button type="button" className="portal-small-button" onClick={() => setSelected(eligible.map((row) => row.student.id))}>Select all without a certificate</button>
              {selected.length > 0 && <button type="button" className="portal-small-button" onClick={() => setSelected([])}>Clear ({selected.length})</button>}
            </div>
            <div className="course-table-wrap">
              <table className="course-table">
                <thead><tr><th><span className="course-sr-only">Select</span></th><th>Student</th><th>Cohort</th><th>Completion</th><th>Performance</th><th>Feedback</th><th>Certificate</th></tr></thead>
                <tbody>
                  {learners.map((row) => {
                    const certificate = activeByStudent[row.student.id]
                    const canSelect = !certificate || certificate.status === 'revoked'
                    return (
                      <tr key={row.student.id} className={selected.includes(row.student.id) ? 'is-selected' : ''}>
                        <td><input type="checkbox" disabled={!canSelect} checked={selected.includes(row.student.id)} onChange={() => toggle(row.student.id)} aria-label={`Select ${row.student.full_name}`} /></td>
                        <td><strong>{row.student.full_name}</strong><small>{row.student.roll_number || row.student.username}</small></td>
                        <td>{cohortLabel(row.student.branch, row.student.year_of_study)}</td>
                        <td className="course-table-progress"><ProgressBar value={row.completion_percent} label={`${row.student.full_name} completion`} /><small>{row.completion_percent}%</small></td>
                        <td>{percentLabel(row.performance_percent)}</td>
                        <td>{row.feedback_submitted ? <CircleCheck size={16} className="course-icon-ok" aria-label="Submitted" /> : <span className="course-muted">—</span>}</td>
                        <td>{certificate ? <StatusBadge className="course-tag" status={certificate.status === 'published' ? 'issued' : certificate.status} label={CERT_LABELS[certificate.status]} /> : <span className="course-muted">—</span>}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <div className="course-form-grid course-form-grid-3">
              <label>Issue date<input type="date" required value={form.issue_date} onChange={(event) => update('issue_date', event.target.value)} /></label>
              <label>Achievement line <span className="course-field-hint">Optional</span><input maxLength={300} value={form.achievement_statement} onChange={(event) => update('achievement_statement', event.target.value)} placeholder="e.g. with distinction" /></label>
            </div>
            <div className="course-certificate-customize">
              <span className="portal-kicker">CUSTOMIZE CERTIFICATE</span>
              <SignatoryPicker value={signatories} onChange={setSignatories} roles={COURSE_SIGNATORY_ROLES} onUploadingChange={setSignatureUploading} />
            </div>
            <div className="course-certificate-design">
              <DesignPicker designs={designs} error={designsError} value={design} onChange={setDesign} />
              <ServerCertificatePreview
                note="Preview with the first selected learner. The certificate ID is assigned when you generate."
                request={{
                  ...design,
                  recipient_name: learners.find((row) => row.student.id === selected[0])?.student.full_name || 'Student Name',
                  title: 'Certificate of Completion',
                  description: 'has successfully completed the course requirements',
                  event_name: course.title,
                  event_category: 'Course',
                  achievement_statement: form.achievement_statement,
                  start_date: course.starts_on || '',
                  end_date: course.ends_on || form.issue_date,
                  issue_date: form.issue_date,
                  signatories: signatoriesPayload(signatories),
                }}
              />
            </div>
            <div className="course-generate-bar">
              <label className="course-check"><input type="checkbox" checked={form.publish} onChange={(event) => update('publish', event.target.checked)} /> Issue immediately (students can download right away)</label>
              <button type="submit" className="portal-primary-button" disabled={busy || signatureUploading || !selected.length}><Award size={15} /> {form.publish ? 'Generate & issue' : 'Generate drafts'}{selected.length ? ` (${selected.length})` : ''}</button>
            </div>
          </>
        )}
      </form>

      <section className="course-section">
        <h4 className="course-subheading">Generated certificates <span>{list.length}</span></h4>
        {list.length === 0 ? <p className="course-muted">No certificates generated for this course yet.</p> : (
          <div className="course-table-wrap">
            <table className="course-table">
              <thead><tr><th>Recipient</th><th>Certificate ID</th><th>Issued on</th><th>Status</th><th><span className="course-sr-only">Actions</span></th></tr></thead>
              <tbody>
                {list.map((certificate) => (
                  <tr key={certificate.id}>
                    <td><strong>{certificate.recipient_name}</strong><small>{[certificate.registration_number, certificate.department].filter(Boolean).join(' · ')}</small></td>
                    <td><code><CertificateIdLink certificate={certificate} /></code></td>
                    <td>{dayLabel(certificate.issue_date)}</td>
                    <td><StatusBadge className="course-tag" status={certificate.status === 'published' ? 'issued' : certificate.status} label={CERT_LABELS[certificate.status]} />{certificate.revoked_reason && <small>{certificate.revoked_reason}</small>}</td>
                    <td>
                      <div className="course-row-actions">
                        <a className="portal-small-button" href={certificate.download_url} aria-label={`Download ${certificate.recipient_name}'s certificate`}><Download size={14} /></a>
                        {certificate.status === 'draft' && <button type="button" className="portal-small-button" disabled={busy} onClick={() => changeStatus(certificate, 'published')}>Issue</button>}
                        {certificate.status === 'published' && <button type="button" className="portal-small-button portal-danger-button" disabled={busy} onClick={() => changeStatus(certificate, 'revoked')}>Revoke</button>}
                        {certificate.status === 'draft' && <button type="button" className="portal-small-button portal-danger-button" disabled={busy} onClick={() => remove(certificate)} aria-label="Delete draft"><Trash2 size={14} /></button>}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

export default function CourseCertificates({ course, isLead, notify }) {
  return isLead ? <LeadCertificates course={course} notify={notify} /> : <StudentCertificate course={course} />
}
