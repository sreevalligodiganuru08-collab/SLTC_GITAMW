import { useEffect, useMemo, useState } from 'react'
import { Award, ChevronLeft, ChevronRight, Download, Eye, FileCheck2, Printer, RotateCcw, Search, Send, Trash2, X } from 'lucide-react'
import { portalApi } from '../lib/portalApi.js'
import { defaultSignatories, signatoriesPayload, signatoryProblem } from '../lib/certificateSignatories.js'
import SignatoryPicker from './certificates/SignatoryPicker.jsx'
import DesignPicker, { ServerCertificatePreview, designName, useCertificateDesigns } from './certificates/DesignPicker.jsx'
import CertificateIdLink from './certificates/CertificateIdLink.jsx'

const CERTIFICATE_COLLEGE = 'Gouthami Institute of Technology and Management for Women ( Autonomous )'
const EMPTY_CERTIFICATES = []

function localDateValue() {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}


const certificateTypes = [
  'Certificate of Participation',
  'Certificate of Completion',
  'Certificate of Appreciation',
  'Certificate of Achievement',
  'Certificate of Excellence',
  'Certificate of Merit',
  'Hackathon Winner Certificate',
  'Workshop Certificate',
  'Bootcamp Completion Certificate',
  'Training Certificate',
  'Special Recognition Certificate',
  'Custom Certificate Title',
]

const initialForm = {
  certificate_type: 'Certificate of Participation',
  event_name: '',
  event_category: '',
  event_description: '',
  event_date: '',
  completion_date: '',
  issue_date: localDateValue(),
  event_mode: 'Offline',
  title: 'Certificate of Participation',
  description: 'is hereby recognized for successfully participating in',
  achievement_statement: '',
  signatory_name: '',
  signatory_designation: '',
  second_signatory_name: '',
  second_signatory_designation: '',
}

// A stored certificate is shown as a picture of its own PDF, so the screen always matches the download.
function CertificatePreview({ certificate }) {
  return (
    <div className="cert-server-preview">
      <img src={`/api/general-certificates/${certificate.id}/download/?as=png`} alt={`${certificate.title} for ${certificate.recipient_name}`} loading="lazy" />
    </div>
  )
}

// `eventScope` (optional) ties the studio to one event, e.g. a bootcamp:
// { payload: { bootcamp_id }, query: '?bootcamp=3', eventName, lockRecipients }. The server
// then accepts only that event's eligible students and skips anyone already certified.
export default function CertificateWorkspace({ isLead, students = [], initialCertificates = EMPTY_CERTIFICATES, onReload, eventScope = null }) {
  const [certificates, setCertificates] = useState(initialCertificates)
  const [view, setView] = useState(isLead ? 'dashboard' : 'student')
  const [form, setForm] = useState(() => (eventScope?.eventName ? { ...initialForm, event_name: eventScope.eventName } : initialForm))
  const [selectedStudents, setSelectedStudents] = useState([])
  const [manualRecipients, setManualRecipients] = useState([])
  const [manualDraft, setManualDraft] = useState({ name: '', recipient_id: '', department: '', college: CERTIFICATE_COLLEGE })
  const [recipientMode, setRecipientMode] = useState('registered')
  const [studentSearch, setStudentSearch] = useState('')
  const [recordFilter, setRecordFilter] = useState('all')
  const [recordSearch, setRecordSearch] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [previewIndex, setPreviewIndex] = useState(0)
  const [generated, setGenerated] = useState([])
  const [signatories, setSignatories] = useState(() => defaultSignatories())
  const [design, setDesign] = useState({ template: 'classic-gold' })
  const { designs, error: designsError } = useCertificateDesigns(eventScope?.payload?.bootcamp_id ? 'bootcamp' : '')
  const [signatureUploading, setSignatureUploading] = useState(false)

  useEffect(() => {
    setCertificates(initialCertificates)
  }, [initialCertificates])

  const update = (key, value) => setForm((current) => ({ ...current, [key]: value }))

  const recipients = useMemo(() => {
    if (recipientMode === 'manual') return manualRecipients
    return selectedStudents.map((userId) => {
      const student = students.find((entry) => entry.id === userId)
      return student ? { user_id: student.id, name: student.full_name, recipient_id: student.username, college: CERTIFICATE_COLLEGE } : null
    }).filter(Boolean)
  }, [manualRecipients, recipientMode, selectedStudents, students])

  const filteredStudents = useMemo(() => {
    const query = studentSearch.trim().toLowerCase()
    return students.filter((student) => !query || [student.full_name, student.username, student.email].some((value) => value?.toLowerCase().includes(query)))
  }, [students, studentSearch])

  const visibleRecords = useMemo(() => certificates.filter((certificate) => {
    if (recordFilter !== 'all' && certificate.status !== recordFilter) return false
    const query = recordSearch.trim().toLowerCase()
    return !query || [certificate.recipient_name, certificate.certificate_id, certificate.event_name].some((value) => value?.toLowerCase().includes(query))
  }), [certificates, recordFilter, recordSearch])

  const reload = async () => {
    const result = await portalApi(`/api/certificates/${eventScope?.query || ''}`)
    setCertificates(result)
    onReload?.()
  }

  const generate = async () => {
    setError('')
    setNotice('')
    if (!form.event_name.trim()) return setError('Event name is required.')
    if (!form.title.trim()) return setError('Certificate title is required.')
    if (!recipients.length) return setError('Select or enter at least one recipient.')
    const signatureProblem = signatoryProblem(signatories)
    if (signatureProblem) return setError(signatureProblem)
    setBusy(true)
    try {
      const result = await portalApi('/api/certificates/', {
        method: 'POST',
        body: JSON.stringify({ ...form, ...design, ...(eventScope?.payload || {}), recipients, signatories: signatoriesPayload(signatories) }),
      })
      if (!result.length) {
        setNotice('Every selected student already has a certificate for this event, so none were generated.')
        await reload()
        return
      }
      setGenerated(result)
      setPreviewIndex(0)
      setView('review')
      setNotice(`${result.length} certificate${result.length === 1 ? '' : 's'} generated as drafts.`)
      await reload()
    } catch (actionError) {
      setError(actionError.message || 'Certificates could not be generated.')
    } finally {
      setBusy(false)
    }
  }

  const publish = async (certificate) => {
    if (!window.confirm('Are you sure you want to publish these certificates? Published certificates will become visible to the selected students in their student portal.')) return
    setBusy(true)
    setError('')
    try {
      await portalApi(`/api/certificates/${certificate.id}/`, { method: 'PATCH', body: JSON.stringify({ status: 'published' }) })
      setNotice('Certificates published successfully.')
      await reload()
      setView('dashboard')
    } catch (actionError) {
      setError(actionError.message || 'Publishing failed.')
    } finally {
      setBusy(false)
    }
  }

  const revoke = async (certificate) => {
    const reason = window.prompt('Reason for revoking this published certificate:')
    if (!reason?.trim()) return
    setBusy(true)
    try {
      await portalApi(`/api/certificates/${certificate.id}/`, { method: 'PATCH', body: JSON.stringify({ status: 'revoked', revoked_reason: reason }) })
      setNotice('Certificate revoked.')
      await reload()
    } catch (actionError) {
      setError(actionError.message || 'The certificate could not be revoked.')
    } finally {
      setBusy(false)
    }
  }


  if (!isLead) {
    return (
      <section className="certificate-workspace">
        {certificates.length === 0 ? (
          <div className="certificate-empty"><Award size={30} /><h3>No certificates yet</h3><p>Your achievements and participation certificates will appear here once published by the SLTC team.</p></div>
        ) : (
          <div className="certificate-student-grid">{certificates.map((certificate) => (
            <article className="certificate-student-card" key={certificate.id}>
              <CertificatePreview certificate={certificate} />
              <div><span className="certificate-status published">Published</span><h3>{certificate.title}</h3><p>{certificate.event_name}</p><small>{certificate.issue_date || 'Issue date not set'} · <CertificateIdLink certificate={certificate} /></small><a className="portal-primary-button" href={`/api/general-certificates/${certificate.id}/download/`} download><Download size={15} /> Download PDF</a></div>
            </article>
          ))}</div>
        )}
      </section>
    )
  }

  if (view === 'studio') {
    const preview = {
      ...design,
      recipient_name: recipients[0]?.name || 'Student Name',
      title: form.title,
      description: form.description,
      event_name: eventScope?.eventName || form.event_name,
      event_category: form.event_category,
      achievement_statement: form.achievement_statement,
      start_date: eventScope?.startDate || form.event_date,
      end_date: eventScope?.endDate || form.completion_date,
      issue_date: form.issue_date,
      signatories: signatoriesPayload(signatories),
    }
    return (
      <section className="certificate-workspace">
        <div className="certificate-section-heading"><div><span className="portal-kicker">CERTIFICATE STUDIO</span><h2>Create a new certificate</h2></div><button className="portal-secondary-button" onClick={() => setView('dashboard')}><X size={15} /> Close</button></div>
        <div className="certificate-studio-layout">
          <div className="certificate-config">
            <details open><summary>1. Select design</summary><DesignPicker designs={designs} error={designsError} value={design} onChange={setDesign} label="Built-in designs and published library templates" /></details>
            <details open><summary>2. Certificate details</summary><div className="certificate-form-grid">
              <label>Certificate type<select value={form.certificate_type} onChange={(event) => { update('certificate_type', event.target.value); if (event.target.value !== 'Custom Certificate Title') update('title', event.target.value) }}><option>Custom Certificate Title</option>{certificateTypes.filter((type) => type !== 'Custom Certificate Title').map((type) => <option key={type}>{type}</option>)}</select></label>
              <label>Certificate title<input value={form.title} onChange={(event) => update('title', event.target.value)} /></label>
              <label>Event name<input value={form.event_name} onChange={(event) => update('event_name', event.target.value)} /></label>
              <label>Event category<input value={form.event_category} onChange={(event) => update('event_category', event.target.value)} /></label>
              <label>Event date<input type="date" value={form.event_date} onChange={(event) => update('event_date', event.target.value)} /></label>
              <label>Completion date<input type="date" value={form.completion_date} onChange={(event) => update('completion_date', event.target.value)} /></label>
              <label>Issue date<input type="date" value={form.issue_date} onChange={(event) => update('issue_date', event.target.value)} /></label>
              <label>Event mode<select value={form.event_mode} onChange={(event) => update('event_mode', event.target.value)}><option>Online</option><option>Offline</option><option>Hybrid</option></select></label>
              <label className="certificate-wide">Certificate description<textarea rows={3} value={form.description} onChange={(event) => update('description', event.target.value)} /></label>
              <label className="certificate-wide">Achievement statement<textarea rows={2} value={form.achievement_statement} onChange={(event) => update('achievement_statement', event.target.value)} /></label>
            </div></details>
            <details open><summary>3. Recipients</summary>{eventScope?.lockRecipients ? <p className="certificate-selected-count">Only students eligible for this event are listed.</p> : <div className="certificate-recipient-tabs"><button className={recipientMode === 'registered' ? 'active' : ''} onClick={() => setRecipientMode('registered')}>Registered students</button><button className={recipientMode === 'manual' ? 'active' : ''} onClick={() => setRecipientMode('manual')}>Manual entry</button></div>}
              {recipientMode === 'registered' ? <div className="certificate-recipient-picker"><div className="certificate-search"><Search size={15} /><input placeholder="Search name or student ID" value={studentSearch} onChange={(event) => setStudentSearch(event.target.value)} /></div>{filteredStudents.map((student) => <label key={student.id}><input type="checkbox" checked={selectedStudents.includes(student.id)} onChange={(event) => setSelectedStudents((current) => event.target.checked ? [...current, student.id] : current.filter((id) => id !== student.id))} /><span><strong>{student.full_name}</strong><small>{student.username} · {student.email}</small></span></label>)}</div> : <div className="certificate-manual"><div className="certificate-form-grid"><label>Full name<input value={manualDraft.name} onChange={(event) => setManualDraft({ ...manualDraft, name: event.target.value })} /></label><label>Student ID<input value={manualDraft.recipient_id} onChange={(event) => setManualDraft({ ...manualDraft, recipient_id: event.target.value })} /></label><label>Department<input value={manualDraft.department} onChange={(event) => setManualDraft({ ...manualDraft, department: event.target.value })} /></label><label>College<input value={CERTIFICATE_COLLEGE} readOnly /></label></div><button type="button" className="portal-secondary-button" onClick={() => { if (!manualDraft.name.trim()) return setError('Recipient name is required.'); setManualRecipients((current) => [...current, { ...manualDraft, college: CERTIFICATE_COLLEGE }]); setManualDraft({ name: '', recipient_id: '', department: '', college: CERTIFICATE_COLLEGE }) }}>+ Add recipient</button><div className="certificate-selected-list">{manualRecipients.map((recipient, index) => <span key={`${recipient.name}-${index}`}>{recipient.name}<button type="button" onClick={() => setManualRecipients((current) => current.filter((_, at) => at !== index))}><X size={12} /></button></span>)}</div></div>}
              {recipients.length > 0 && <p className="certificate-selected-count">{recipients.length} recipient{recipients.length === 1 ? '' : 's'} selected</p>}
            </details>
            <details open><summary>4. Customize certificate</summary><SignatoryPicker value={signatories} onChange={setSignatories} onUploadingChange={setSignatureUploading} /></details>
            {error && <p className="portal-error">{error}</p>}
            <button type="button" className="portal-primary-button certificate-generate" disabled={busy || signatureUploading} onClick={generate}>{busy ? 'Generating…' : 'Generate Certificates'}</button>
          </div>
          <aside className="certificate-preview-panel"><div className="certificate-preview-heading"><div><span className="portal-kicker">LIVE PREVIEW</span><strong>{designName(designs, design)}</strong></div></div><ServerCertificatePreview request={preview} note="Rendered by the same engine as the PDF. The certificate ID is assigned when you generate." /></aside>
        </div>
      </section>
    )
  }

  if (view === 'review') {
    const certificate = generated[previewIndex]
    return (
      <section className="certificate-workspace"><div className="certificate-section-heading"><div><span className="portal-kicker">DRAFT REVIEW</span><h2>Review generated certificates</h2></div><button className="portal-secondary-button" onClick={() => setView('dashboard')}>Close</button></div>
        {certificate ? <><div className="certificate-review-toolbar"><strong>{previewIndex + 1} of {generated.length}</strong><span>{certificate.recipient_name} · {certificate.certificate_id}</span><div><button onClick={() => setPreviewIndex((previewIndex - 1 + generated.length) % generated.length)}><ChevronLeft size={16} /></button><button onClick={() => setPreviewIndex((previewIndex + 1) % generated.length)}><ChevronRight size={16} /></button><a href={`/api/general-certificates/${certificate.id}/download/`} download><Printer size={15} /> PDF</a></div></div><CertificatePreview certificate={certificate} /><div className="certificate-review-actions"><button className="portal-secondary-button" onClick={() => setView('studio')}>Edit details</button><button className="portal-secondary-button" disabled={busy} onClick={() => setView('dashboard')}><FileCheck2 size={15} /> Save as Draft</button><button className="portal-primary-button" disabled={busy} onClick={() => publish(certificate)}><Send size={15} /> Publish Certificate</button></div></> : null}
      </section>
    )
  }

  const stats = {
    generated: certificates.length,
    published: certificates.filter((certificate) => certificate.status === 'published').length,
    drafts: certificates.filter((certificate) => certificate.status === 'draft').length,
    recipients: new Set(certificates.filter((certificate) => certificate.status === 'published').map((certificate) => certificate.recipient)).size,
  }
  return (
    <section className="certificate-workspace">
      <div className="certificate-section-heading"><div><span className="portal-kicker">LEAD CONTROLLED</span><h2>Certificate Management</h2></div><button className="portal-primary-button" onClick={() => setView('studio')}><Award size={16} /> Create New Certificate</button></div>
      {notice && <p className="portal-success">{notice}</p>}
      {error && <p className="portal-error">{error}</p>}
      <div className="certificate-stat-grid">{[['Total generated', stats.generated], ['Published', stats.published], ['Draft certificates', stats.drafts], ['Students received', stats.recipients]].map(([label, value]) => <article key={label}><strong>{value}</strong><span>{label}</span></article>)}</div>
      <div className="certificate-record-toolbar"><div className="certificate-record-filters">{['all', 'draft', 'published', 'revoked'].map((filter) => <button key={filter} className={recordFilter === filter ? 'active' : ''} onClick={() => setRecordFilter(filter)}>{filter}</button>)}</div><div className="certificate-search"><Search size={15} /><input placeholder="Search student, ID, or event" value={recordSearch} onChange={(event) => setRecordSearch(event.target.value)} /></div></div>
      <div className="certificate-table-wrap"><table className="certificate-table"><thead><tr><th>Certificate ID</th><th>Recipient</th><th>Type</th><th>Event</th><th>Template</th><th>Issue date</th><th>Status</th><th>Actions</th></tr></thead><tbody>{visibleRecords.map((certificate) => <tr key={certificate.id}><td><CertificateIdLink certificate={certificate} /></td><td>{certificate.recipient_name}</td><td>{certificate.certificate_type}</td><td>{certificate.event_name}</td><td>{designs.builtins.find((item) => item.key === certificate.template)?.name || certificate.template}</td><td>{certificate.issue_date || '—'}</td><td><span className={`certificate-status ${certificate.status}`}>{certificate.status}</span></td><td><div className="certificate-row-actions"><a href={`/api/general-certificates/${certificate.id}/download/`} title="Download PDF"><Download size={15} /></a>{certificate.status === 'draft' && <button title="Publish" onClick={() => publish(certificate)}><Send size={15} /></button>}{certificate.status === 'published' && <button title="Revoke" onClick={() => revoke(certificate)}><RotateCcw size={15} /></button>}</div></td></tr>)}</tbody></table>{visibleRecords.length === 0 && <div className="certificate-empty small"><FileCheck2 size={24} /><h3>No certificate records</h3><p>Generated, published, and revoked certificates will appear here.</p></div>}</div>
    </section>
  )
}
