import { useEffect, useRef, useState } from 'react'
import { portalApi, portalBlob } from '../../lib/portalApi.js'
import '../../certificateTemplates.css'

// Shared by the course, bootcamp and hackathon certificate screens: the built-in designs plus
// the published templates from the Lead's Certificate Templates library.
//   value     { template: 'classic-gold' } or { template_id: 12 }
//   category  'course' | 'bootcamp' | 'hackathon' (templates are filtered to it)

export function designKey(value) {
  return value?.template_id ? `t:${value.template_id}` : `b:${value?.template || 'classic-gold'}`
}

export function useCertificateDesigns(category) {
  const [designs, setDesigns] = useState({ builtins: [], templates: [] })
  const [error, setError] = useState('')
  useEffect(() => {
    let cancelled = false
    portalApi(`/api/certificate-designs/?category=${category}`)
      .then((result) => { if (!cancelled) setDesigns(result) })
      .catch((loadError) => { if (!cancelled) setError(loadError.message) })
    return () => { cancelled = true }
  }, [category])
  return { designs, error }
}

export function designName(designs, value) {
  if (value?.template_id) return designs.templates.find((item) => item.id === value.template_id)?.name || 'Library template'
  return designs.builtins.find((item) => item.key === (value?.template || 'classic-gold'))?.name || value?.template || 'Classic Gold'
}

export default function DesignPicker({ designs, error, value, onChange, label = 'Certificate design' }) {
  const selected = designKey(value)
  return (
    <div className="cert-design-picker">
      <span>{label}</span>
      {error && <p className="portal-error" role="alert">{error}</p>}
      {designs.templates.length > 0 && (
        <div className="cert-design-group">
          <small>From your template library</small>
          <div className="cert-design-options">
            {designs.templates.map((item) => (
              <button key={item.id} type="button" className={`cert-design-option${selected === `t:${item.id}` ? ' selected' : ''}`} aria-pressed={selected === `t:${item.id}`} onClick={() => onChange({ template_id: item.id })}>
                <img src={item.preview_url} alt="" loading="lazy" />
                <span>{item.name}<small> · v{item.version}</small></span>
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="cert-design-group">
        <small>Built-in designs</small>
        <div className="cert-design-options">
          {designs.builtins.map((item) => (
            <button key={item.key} type="button" className={`cert-design-option${selected === `b:${item.key}` ? ' selected' : ''}`} aria-pressed={selected === `b:${item.key}`} onClick={() => onChange({ template: item.key })}>
              <img src={item.preview_url} alt="" loading="lazy" />
              <span>{item.name}</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}

// The certificate as the server will print it, re-rendered (debounced) when the details change.
export function ServerCertificatePreview({ request, note }) {
  const [url, setUrl] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const urlRef = useRef('')
  const body = JSON.stringify(request)

  useEffect(() => {
    let cancelled = false
    const timer = setTimeout(() => {
      setBusy(true)
      portalBlob('/api/certificate-designs/preview/', { method: 'POST', body })
        .then((blob) => {
          if (cancelled) return
          const next = URL.createObjectURL(blob)
          if (urlRef.current) URL.revokeObjectURL(urlRef.current)
          urlRef.current = next
          setUrl(next)
          setError('')
        })
        .catch((renderError) => { if (!cancelled) setError(renderError.message) })
        .finally(() => { if (!cancelled) setBusy(false) })
    }, 500)
    return () => { cancelled = true; clearTimeout(timer) }
  }, [body])

  useEffect(() => () => { if (urlRef.current) URL.revokeObjectURL(urlRef.current) }, [])

  return (
    <div className="cert-server-preview" aria-busy={busy}>
      {url ? <img src={url} alt="Certificate preview, as it will be printed" style={{ opacity: busy ? 0.8 : 1 }} /> : <div className="certificate-empty small">Rendering preview…</div>}
      {error && <p className="portal-error" role="alert">{error}</p>}
      {note && <p>{note}</p>}
    </div>
  )
}
