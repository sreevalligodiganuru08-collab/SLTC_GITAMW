import { useState } from 'react'
import { PenLine, Upload, X } from 'lucide-react'
import '../../certificateSignatories.css'
import { portalApi } from '../../lib/portalApi.js'
import {
  EVENT_SIGNATORY_ROLES, MAX_SIGNATORIES, SIGNATORY_ROLES, toggleSignatory, updateSignatory,
} from '../../lib/certificateSignatories.js'

// "Customize certificate" signatures: choose who signs (Community Lead/Member,
// HOD with department, Faculty Coordinator, Principal, and for courses the
// instructor), type the printed name, and upload each digital signature.
export default function SignatoryPicker({ value, onChange, roles = EVENT_SIGNATORY_ROLES, onUploadingChange }) {
  const [uploading, setUploading] = useState('')
  const [error, setError] = useState('')
  const chosen = new Set(value.map((item) => item.role))

  async function upload(role, file) {
    if (!file) return
    setError('')
    setUploading(role)
    onUploadingChange?.(true)
    try {
      const formData = new FormData()
      formData.append('signature_file', file)
      const result = await portalApi('/api/certificate-signature-preview/', { method: 'POST', body: formData })
      onChange(updateSignatory(value, role, { signature_data: result.data }))
    } catch (uploadError) {
      setError(`${SIGNATORY_ROLES[role].label}: ${uploadError.message}`)
    } finally {
      setUploading('')
      onUploadingChange?.(false)
    }
  }

  return (
    <fieldset className="signatory-picker">
      <legend>Signatures on the certificate</legend>
      <p>Choose up to {MAX_SIGNATORIES} signatures. Upload each digital signature as a transparent PNG or a PDF (the first page is used); without an upload, a blank signing line is printed.</p>
      <div className="signatory-choices" role="group" aria-label="Choose signatures">
        {roles.map((role) => {
          const meta = SIGNATORY_ROLES[role]
          const on = chosen.has(role)
          const full = !on && value.length >= MAX_SIGNATORIES
          return (
            <label key={role} className={`signatory-choice${on ? ' is-on' : ''}${full ? ' is-disabled' : ''}`}>
              <input type="checkbox" checked={on} disabled={full} onChange={() => onChange(toggleSignatory(value, role, roles))} />
              <span><strong>{meta.label}</strong><small>{meta.hint}</small></span>
            </label>
          )
        })}
      </div>

      {value.length > 0 && (
        <div className="signatory-cards">
          {value.map((item) => {
            const meta = SIGNATORY_ROLES[item.role]
            const busy = uploading === item.role
            return (
              <div key={item.role} className="signatory-card" data-role={item.role}>
                <div className="signatory-card-head">
                  <strong><PenLine size={14} /> {meta.title || meta.label}</strong>
                  <button type="button" className="signatory-remove" aria-label={`Remove ${meta.label} signature`} onClick={() => onChange(toggleSignatory(value, item.role, roles))}><X size={14} /></button>
                </div>
                <label>Printed name <span className="signatory-optional">Optional</span>
                  <input value={item.name} maxLength={160} placeholder={meta.label} onChange={(event) => onChange(updateSignatory(value, item.role, { name: event.target.value }))} />
                </label>
                {item.role === 'hod' && (
                  <label>Department name <span className="signatory-required">Required</span>
                    <input value={item.department} maxLength={120} placeholder="e.g. Computer Science and Engineering" onChange={(event) => onChange(updateSignatory(value, item.role, { department: event.target.value }))} />
                  </label>
                )}
                {item.signature_data ? (
                  <div className="signatory-ready">
                    <img src={item.signature_data} alt={`${meta.label} signature preview`} />
                    <button type="button" aria-label={`Remove ${meta.label} digital signature`} onClick={() => onChange(updateSignatory(value, item.role, { signature_data: '' }))}><X size={14} /></button>
                  </div>
                ) : (
                  <label className={`signatory-upload${busy ? ' is-busy' : ''}`}>
                    <Upload size={14} /> {busy ? 'Preparing signature…' : `Upload ${meta.label} signature`}
                    <input type="file" accept="image/png,application/pdf,.pdf,.png" disabled={Boolean(uploading)} aria-label={`Upload ${meta.label} signature`} onChange={(event) => { upload(item.role, event.target.files?.[0]); event.target.value = '' }} />
                  </label>
                )}
              </div>
            )
          })}
        </div>
      )}
      {error && <p className="portal-error">{error}</p>}
    </fieldset>
  )
}

// The signature row of a certificate preview, for certificates customised with
// signatories. `rows` are { name, designation, signature_data }.
export function SignatoryFooter({ rows, idLine }) {
  return (
    <>
      <div className="certificate-footer certificate-footer-signatories" style={{ '--signatories': rows.length }}>
        {rows.map((row) => (
          <div className="certificate-signature" key={row.role || row.name}>
            <i aria-hidden="true">{row.signature_data && <img src={row.signature_data} alt="" />}</i>
            <strong>{row.name}</strong>
            <span>{row.designation}</span>
          </div>
        ))}
      </div>
      <p className="certificate-footer-id">{idLine}</p>
    </>
  )
}
