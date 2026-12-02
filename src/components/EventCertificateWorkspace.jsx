import { useEffect, useMemo, useState } from 'react'
import { Award, Download, Maximize2, Minimize2, Search, Send, X } from 'lucide-react'
import { portalApi } from '../lib/portalApi.js'

const types = [
  ['Participation', 'Participation Certificate'],
  ['Winner', 'Winner Certificate'],
  ['First Prize', 'First Prize Certificate'],
  ['Second Prize', 'Second Prize Certificate'],
  ['Third Prize', 'Third Prize Certificate'],
  ['Runner-Up', 'Runner-Up Certificate'],
  ['Finalist', 'Finalist Certificate'],
  ['Appreciation', 'Appreciation Certificate'],
  ['Volunteer', 'Volunteer Certificate'],
  ['Organizer', 'Organizer Certificate'],
  ['Custom', 'Custom Certificate'],
]

const templates = [
  ['classic-gold', 'Classic Gold'],
  ['royal-gold', 'Royal Blue & Gold'],
  ['modern-navy', 'Premium Navy'],
  ['minimal', 'Modern Minimal'],
  ['achievement', 'Academic Excellence'],
  ['technology', 'Modern Technology'],
  ['ivory', 'Elegant Ivory'],
  ['innovation', 'Creative Innovation'],
]

function localDateValue() {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}

function readableDate(value) {
  if (!value) return 'Not selected'
  const date = new Date(`${value}T00:00:00`)
  return Number.isNaN(date.getTime()) ? 'Not selected' : new Intl.DateTimeFormat(undefined, { dateStyle: 'long' }).format(date)
}

function eventDateLabel(start, end) {
  const first = readableDate(start)
  const last = readableDate(end)
  if (first === 'Not selected') return last === 'Not selected' ? '' : last
  if (last === 'Not selected' || first === last) return first
  return `${first} - ${last}`
}

export default function EventCertificateWorkspace({ hackathon, isLead = true }) {
  const [tab, setTab] = useState('overview')
  const [dashboard, setDashboard] = useState(null)
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [certificateType, setCertificateType] = useState(types[0][1])
  const [certificateHeading, setCertificateHeading] = useState(types[0][1])
  const [template, setTemplate] = useState(templates[0][0])
  const [recipientMode, setRecipientMode] = useState('individual')
  const [selectedIds, setSelectedIds] = useState([])
  const [searchText, setSearchText] = useState('')
  const [awardPosition, setAwardPosition] = useState('')
  const [customMessage, setCustomMessage] = useState('')
  const [issueDate, setIssueDate] = useState(localDateValue)
  const [replace, setReplace] = useState(false)
  const [previewFullscreen, setPreviewFullscreen] = useState(false)
  const [leadSignature, setLeadSignature] = useState('')
  const [memberSignature, setMemberSignature] = useState('')
  const [signatureUploading, setSignatureUploading] = useState('')

  useEffect(() => {
    if (!previewFullscreen) return undefined
    const closeOnEscape = (event) => {
      if (event.key === 'Escape') setPreviewFullscreen(false)
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => window.removeEventListener('keydown', closeOnEscape)
  }, [previewFullscreen])

  async function load() {
    if (!hackathon) return
    setLoading(true)
    try {
      setDashboard(await portalApi(`/api/hackathons/${hackathon.id}/certificate-dashboard/`))
    } catch (actionError) {
      setError(actionError.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [hackathon?.id])

  const individuals = dashboard?.individuals || []
  const teams = dashboard?.teams || []
  const certificates = dashboard?.certificates || []
  const filteredIndividuals = useMemo(() => {
    const query = searchText.trim().toLowerCase()
    return individuals.filter((row) => !query || `${row.name} ${row.registration_number} ${row.team_name}`.toLowerCase().includes(query))
  }, [individuals, searchText])
  const filteredTeams = useMemo(() => {
    const query = searchText.trim().toLowerCase()
    return teams.filter((row) => !query || `${row.name} ${row.leader?.name}`.toLowerCase().includes(query))
  }, [teams, searchText])

  function toggleId(id) {
    setSelectedIds((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id])
  }

  async function uploadSignature(kind, file) {
    const setSignature = kind === 'lead' ? setLeadSignature : setMemberSignature
    if (!file) {
      setSignature('')
      return
    }
    setError('')
    setSignatureUploading(kind)
    try {
      const formData = new FormData()
      formData.append('signature_file', file)
      const result = await portalApi('/api/certificate-signature-preview/', {
        method: 'POST',
        body: formData,
      })
      setSignature(result.data)
    } catch (uploadError) {
      setError(uploadError.message)
    } finally {
      setSignatureUploading('')
    }
  }

  function buildRecipients() {
    if (recipientMode === 'team') {
      return teams.filter((team) => selectedIds.includes(team.id)).flatMap((team) =>
        (team.members.length ? team.members : [team.leader]).map((member) => ({
          user_id: member.id,
          name: member.name,
          recipient_id: member.username || '',
          team_id: team.id,
          team_name: team.name,
        }))
      )
    }
    return individuals.filter((row) => selectedIds.includes(row.id)).map((row) => ({
      user_id: row.id,
      name: row.name,
      recipient_id: row.registration_number,
      team_id: row.team_id,
      team_name: row.team_name,
    }))
  }

  async function generate() {
    setError('')
    setNotice('')
    const recipients = buildRecipients()
    if (!recipients.length) return setError('Select at least one eligible recipient.')
    setBusy(true)
    try {
      const title = certificateHeading.trim() || (
        certificateType === 'Custom Certificate' ? 'Custom Certificate' : certificateType
      )
      const result = await portalApi('/api/certificates/', {
        method: 'POST',
        body: JSON.stringify({
          hackathon_id: hackathon.id,
          recipients,
          certificate_type: certificateType,
          event_name: dashboard.event.title,
          event_category: dashboard.event.theme || 'Hackathon',
          event_description: customMessage,
          title,
          description: customMessage || 'is hereby recognized for outstanding participation and contribution.',
          achievement_statement: awardPosition ? `Awarded: ${awardPosition}` : '',
          award_position: awardPosition,
          template,
          issue_date: issueDate,
          signatory_name: 'Community Lead',
          signatory_designation: 'Community Lead',
          second_signatory_name: 'Community Member',
          second_signatory_designation: 'Community Member',
          community_lead_signature_data: leadSignature,
          community_member_signature_data: memberSignature,
          replace,
        }),
      })
      setNotice(`${result.length} certificate${result.length === 1 ? '' : 's'} generated as drafts.`)
      setTab('generated')
      await load()
    } catch (actionError) {
      setError(actionError.message)
    } finally {
      setBusy(false)
    }
  }

  async function publish(ids) {
    if (!window.confirm(`Publish ${ids ? ids.length : 'all eligible generated'} certificate(s)?`)) return
    setBusy(true)
    setError('')
    try {
      const result = await portalApi(`/api/hackathons/${hackathon.id}/certificates/publish/`, {
        method: 'POST',
        body: JSON.stringify(ids ? { ids } : {}),
      })
      setNotice(`${result.published} certificate(s) published.`)
      await load()
    } catch (actionError) {
      setError(actionError.message)
    } finally {
      setBusy(false)
    }
  }

  if (!isLead) return null
  const summary = dashboard?.summary
  const selectedTeam = filteredTeams.find((row) => selectedIds.includes(row.id))
  const selectedIndividual = filteredIndividuals.find((row) => selectedIds.includes(row.id))
  const previewName = recipientMode === 'team'
    ? selectedTeam?.members[0]?.name || selectedTeam?.leader?.name || 'Student Name'
    : selectedIndividual?.name || 'Student Name'
  const previewTeamId = recipientMode === 'team' ? selectedTeam?.id : selectedIndividual?.team_id
  const visibleCertificates = certificates.filter((row) => tab === 'published'
    ? row.status === 'published'
    : row.status === 'draft')

  return (
    <div className="event-certificate-workspace">
      {dashboard && (
        <header className="event-certificate-header">
          {dashboard.event.banner_download && <img src={dashboard.event.banner_download} alt="" />}
          <div><span className="portal-kicker">EVENT CERTIFICATE MANAGEMENT</span><h2>{dashboard.event.title}</h2><p>{dashboard.event.date} · {dashboard.event.type} · {dashboard.event.venue_or_mode}</p></div>
        </header>
      )}

      {summary && <div className="certificate-stat-grid">
        {[['Registered participants', summary.registered_participants], ['Participating students', summary.participating_students], ['Participating teams', summary.participating_teams], ['Eligible recipients', summary.eligible_recipients], ['Generated', summary.certificates_generated], ['Published', summary.certificates_published], ['Pending publication', summary.certificates_pending]]
          .map(([label, value]) => <article key={label}><strong>{value}</strong><span>{label}</span></article>)}
      </div>}

      <nav className="certificate-record-filters" aria-label="Certificate sections">
        {['overview', 'generate', 'templates', 'generated', 'published'].map((item) => (
          <button key={item} className={tab === item ? 'active' : ''} onClick={() => setTab(item)}>{item}</button>
        ))}
      </nav>
      {error && <p className="portal-error">{error}</p>}
      {notice && <p className="portal-success">{notice}</p>}

      {loading && <p className="portal-inline-meta">Loading certificate workspace…</p>}
      {tab === 'overview' && dashboard && (
        <section className="event-certificate-overview">
          <article><Award size={22} /><div><strong>Certificate overview</strong><p>Manage personalized certificates for this event only. Existing records remain preserved.</p></div></article>
          <button className="portal-primary-button" onClick={() => setTab('generate')}>Create certificates</button>
        </section>
      )}

      {tab === 'generate' && dashboard && (
        <section className="event-certificate-builder">
          <div className="event-certificate-config">
            <section className="event-certificate-step">
              <div className="event-certificate-step-heading"><span>01</span><div><h3>Choose certificate type</h3><p>Select the award that matches the recipient’s achievement.</p></div></div>
              <div className="event-certificate-type-grid">{types.map(([key, label]) => (
                <button type="button" key={key} className={certificateType === label ? 'selected' : ''} onClick={() => { setCertificateType(label); setCertificateHeading(label) }}><strong>{label}</strong></button>
              ))}</div>
            </section>
            <section className="event-certificate-step">
            <div className="event-certificate-step-heading"><span>02</span><div><h3>Select recipients</h3><p>Only participants registered for this event are listed.</p></div></div>
              <div className="certificate-recipient-tabs"><button className={recipientMode === 'individual' ? 'active' : ''} onClick={() => { setRecipientMode('individual'); setSelectedIds([]) }}>Individual students</button><button className={recipientMode === 'team' ? 'active' : ''} onClick={() => { setRecipientMode('team'); setSelectedIds([]) }}>Teams</button></div>
              <div className="certificate-search"><Search size={15} /><input value={searchText} onChange={(event) => setSearchText(event.target.value)} placeholder="Search student or team" /></div>
              <div className="event-certificate-recipient-list">
                {(recipientMode === 'individual' ? filteredIndividuals : filteredTeams).map((row) => (
                  <label key={row.id}><input type="checkbox" checked={selectedIds.includes(row.id)} onChange={() => toggleId(row.id)} /><span><strong>{recipientMode === 'individual' ? row.name : row.name}</strong><small>{recipientMode === 'individual' ? `${row.registration_number} · ${row.team_name || 'Individual'}` : `${row.members.length} members · ${row.leader?.name}`}</small></span></label>
                ))}
              </div>
              <div className="event-certificate-selection-actions"><button type="button" onClick={() => setSelectedIds((recipientMode === 'individual' ? filteredIndividuals : filteredTeams).map((row) => row.id))}>Select all</button><button type="button" onClick={() => setSelectedIds([])}>Clear</button><strong>{selectedIds.length} selected</strong></div>
            </section>
            <section className="event-certificate-step">
              <div className="event-certificate-step-heading"><span>03</span><div><h3>Customize certificate</h3><p>Event and recipient details are filled in automatically.</p></div></div>
              <div className="event-certificate-custom-fields">
                <label>Certificate heading<input value={certificateHeading} maxLength={180} onChange={(event) => setCertificateHeading(event.target.value)} /></label>
                <label>Short message <span className="event-certificate-optional">Optional</span><textarea rows={2} value={customMessage} maxLength={300} onChange={(event) => setCustomMessage(event.target.value)} placeholder="Add a short personalized message" /></label>
                <label>Issue date<input type="date" value={issueDate} onChange={(event) => setIssueDate(event.target.value)} /></label>
                {/Winner|Prize|Runner/.test(certificateType) && <label>Position or award<input value={awardPosition} onChange={(event) => setAwardPosition(event.target.value)} placeholder="e.g. First Prize" /></label>}
                <fieldset className="event-certificate-signatures">
                  <legend>Authorized signatures</legend>
                  <p>Upload a transparent PNG or a PDF. For PDFs, the first page is used.</p>
                  <div className="event-certificate-signature-fields">
                    {[
                      ['lead', 'Community Lead', leadSignature],
                      ['member', 'Community Member', memberSignature],
                    ].map(([kind, label, signature]) => (
                      <label key={kind} className="event-certificate-signature-upload">
                        <span>{label}</span>
                        <input type="file" accept="image/png,application/pdf,.pdf,.png" disabled={signatureUploading === kind} onChange={(event) => { uploadSignature(kind, event.target.files?.[0]); event.target.value = '' }} />
                        {signature && <span className="event-certificate-signature-ready"><img src={signature} alt={`${label} signature preview`} /><button type="button" aria-label={`Remove ${label} signature`} onClick={() => uploadSignature(kind, null)}><X size={14} /></button></span>}
                      </label>
                    ))}
                  </div>
                  {signatureUploading && <small className="event-certificate-signature-status">Preparing {signatureUploading === 'lead' ? 'Community Lead' : 'Community Member'} signature…</small>}
                </fieldset>
                <label className="event-certificate-replace"><input type="checkbox" checked={replace} onChange={(event) => setReplace(event.target.checked)} /> Replace existing matching certificates</label>
              </div>
            </section>
            <button className="portal-primary-button event-certificate-generate" disabled={busy || Boolean(signatureUploading) || !issueDate || selectedIds.length === 0} onClick={generate}>{busy ? 'Generating…' : `Generate ${buildRecipients().length || ''} Certificate${buildRecipients().length === 1 ? '' : 's'}`}</button>
          </div>
          <aside className={`certificate-preview-panel event-certificate-preview-panel${previewFullscreen ? ' is-fullscreen' : ''}`} role={previewFullscreen ? 'dialog' : undefined} aria-modal={previewFullscreen || undefined} aria-label={previewFullscreen ? 'Fullscreen certificate preview' : undefined}>
            <div className="event-certificate-preview-heading"><div><span className="portal-kicker">LIVE PREVIEW</span><strong>{templates.find(([id]) => id === template)?.[1]}</strong></div><div className="event-certificate-preview-actions"><button type="button" className="portal-secondary-button" onClick={() => setPreviewFullscreen((open) => !open)}><span>{previewFullscreen ? 'Exit full screen' : 'Full screen'}</span>{previewFullscreen ? <Minimize2 size={16} /> : <Maximize2 size={16} />}</button><button type="button" className="portal-secondary-button" onClick={() => { setPreviewFullscreen(false); setTab('templates') }}>Choose template</button></div></div>
            <CertificatePreview name={previewName} type={certificateHeading || certificateType} event={dashboard.event} template={template} awardPosition={awardPosition} message={customMessage} issueDate={readableDate(issueDate)} teamId={previewTeamId} leadSignature={leadSignature} memberSignature={memberSignature} />
            <p className="event-certificate-preview-note">A unique certificate ID is assigned when you generate certificates. The preview displays your selected issue date.</p>
          </aside>
        </section>
      )}

      {tab === 'templates' && (
        <section className="event-certificate-template-grid">{templates.map(([id, name]) => (
          <button key={id} className={template === id ? 'selected' : ''} onClick={() => { setTemplate(id); setTab('generate') }}><div className={`certificate-template-mini certificate-${id}`}><img src="/assets/sltc-primary-logo.png" alt="" /><b>{name}</b><span>Student Name</span></div><strong>{name}</strong></button>
        ))}</section>
      )}

      {(tab === 'generated' || tab === 'published') && (
        <section className="certificate-table-wrap">
          {tab === 'generated' && certificates.filter((row) => row.status === 'draft').length > 0 && <div className="event-certificate-bulk"><button className="portal-primary-button" onClick={() => publish(certificates.filter((row) => row.status === 'draft').map((row) => row.id))}><Send size={15} /> Publish selected drafts</button></div>}
          <table className="certificate-table"><thead><tr><th>Recipient</th><th>Certificate ID</th><th>Type</th><th>Team</th><th>Template</th><th>Issue date</th><th>Status</th><th>Actions</th></tr></thead><tbody>
            {visibleCertificates.map((row) => (
              <tr key={row.id}><td>{row.recipient_name}</td><td>{row.certificate_id}</td><td>{row.certificate_type}</td><td>{row.team_name || '—'}</td><td>{templates.find(([id]) => id === row.template)?.[1] || row.template}</td><td>{row.issue_date || '—'}</td><td><span className={`certificate-status ${row.status}`}>{row.status}</span></td><td><div className="certificate-row-actions"><a href={`/api/general-certificates/${row.id}/download/`} title="Download"><Download size={15} /></a>{row.status === 'draft' && <button title="Publish" onClick={() => publish([row.id])}><Send size={15} /></button>}</div></td></tr>
            ))}
          </tbody></table>
          {visibleCertificates.length === 0 && <div className="certificate-empty small"><Award size={24} /><h3>{tab === 'published' ? 'No published certificates yet' : 'No generated certificates yet'}</h3></div>}
        </section>
      )}
    </div>
  )
}

function CertificatePreview({ name, type, event, template, awardPosition, message, issueDate, teamId, leadSignature, memberSignature }) {
  const certificateMessage = message?.trim().replace(/[.!?]+$/, '') || 'is hereby recognized for outstanding participation and contribution'
  const dates = eventDateLabel(event.start_date, event.end_date)
  return (
    <div className={`certificate-sheet certificate-${template}`}>
      <div className="certificate-border" />
      <div className="certificate-content">
        <div className="certificate-header">
          <img src="/assets/sltc-primary-logo.png" alt="SLTC" className="certificate-logo" />
          <p className="certificate-org">STUDENT-LED TECH COMMUNITY</p>
          <p className="certificate-college">Gounthami Institute of Technology and Management for Women ( Autonomous )</p>
          <div className="certificate-separator"><span /></div>
        </div>
        <div className="certificate-main">
          <h2>{type}</h2>
          <p className="certificate-presented">This certificate is proudly presented to</p>
          <h3 className="certificate-recipient">{name}</h3>
          <p className="certificate-description">{certificateMessage} in {event.title}.</p>
          {awardPosition && <p className="certificate-achievement">Awarded: {awardPosition}</p>}
          {dates && <p className="certificate-event-date">Event dates: {dates}</p>}
        </div>
        <div className="certificate-footer">
          <div className="certificate-signature"><i aria-hidden="true">{leadSignature && <img src={leadSignature} alt="" />}</i><strong>Community Lead</strong><span>Community Lead</span></div>
          <div className="certificate-id">
            {teamId && <span>Team ID: {teamId}</span>}
            <strong>Assigned on generation</strong>
            <span>Issue date: {issueDate || 'Not selected'}</span>
          </div>
          <div className="certificate-signature"><i aria-hidden="true">{memberSignature && <img src={memberSignature} alt="" />}</i><strong>Community Member</strong><span>Community Member</span></div>
        </div>
      </div>
    </div>
  )
}
