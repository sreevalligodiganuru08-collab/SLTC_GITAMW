import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, Archive, ArrowLeft, Copy, Download, Eye, EyeOff, FileUp, ImageUp, Pencil, Plus, RotateCcw, Search, Send, Sparkles, Trash2, Type, Wand2, X } from 'lucide-react'
import './canvas/canvasEditor.css'

const CanvasEditor = lazy(() => import('./canvas/CanvasEditor.jsx'))
import { portalApi, portalBlob } from '../../lib/portalApi.js'
import StatusBadge from '../StatusBadge.jsx'
import '../../certificateTemplates.css'

// The Lead's shared certificate template library (courses, bootcamps and hackathons).
// Every preview here is a PNG of the PDF the server prints, so what the Lead sees is
// exactly what students download.

const CATEGORY_LABELS = { course: 'Courses', bootcamp: 'Bootcamps', hackathon: 'Hackathons' }
const STATUS_TABS = [['active', 'Active'], ['published', 'Published'], ['draft', 'Drafts'], ['archived', 'Archived']]
const FIELD_LABELS = {
  logo: 'SLTC logo', organization: 'Community & college', title: 'Certificate title', event: 'Program / event name', presented: '“Presented to” line',
  name: 'Student name', description: 'Achievement, event & dates', signatures: 'Signatures', footer: 'Certificate ID & issue date', qr: 'Verification QR code',
}
// The institutional designs print both logos and the college header, and the event name on its own line.
const INSTITUTIONAL_FIELD_LABELS = { logo: 'College emblem & SLTC logo', organization: 'College & department', description: 'Achievement & dates' }
const isInstitutional = (design) => design?.layout === 'institutional'
const fieldLabel = (key, design) => (isInstitutional(design) && INSTITUTIONAL_FIELD_LABELS[key]) || FIELD_LABELS[key] || key
// Only the fields this design has (older designs have no separate event line).
const designFields = (options, design) => options.fields.filter((key) => design.fields?.[key])
const COLOR_LABELS = { background: 'Background', primary: 'Headings & frame', accent: 'Gold accent', text: 'Student name', muted: 'Body text' }
const BORDER_LABELS = { double: 'Double rule', single: 'Single rule', thick: 'Bold frame', band: 'Side band', none: 'No border' }
const PATTERN_LABELS = { none: 'None', dots: 'Dotted corners', grid: 'Technology grid', rays: 'Royal corners', waves: 'Ribbons' }
const STATUS_TONE = { draft: 'draft', published: 'published', archived: 'closed' }

function useDebounced(value, delay) {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delay)
    return () => clearTimeout(timer)
  }, [value, delay])
  return debounced
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}

export default function CertificateTemplates({ notify }) {
  const [templates, setTemplates] = useState([])
  const [references, setReferences] = useState([])
  const [options, setOptions] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [statusTab, setStatusTab] = useState('active')
  const [category, setCategory] = useState('')
  const [search, setSearch] = useState('')
  const [editing, setEditing] = useState(null) // null = library; {} = new (classic form); template = edit
  const [viewing, setViewing] = useState(null)
  const [creating, setCreating] = useState(false) // the new-template gallery
  const [canvas, setCanvas] = useState(null) // { template, design } open in the visual editor
  const [canvasOptions, setCanvasOptions] = useState(null)

  const say = useCallback((message, kind = 'success') => { if (notify) notify(message, kind) }, [notify])

  const load = useCallback(async () => {
    setError('')
    try {
      const status = statusTab === 'active' ? '' : statusTab
      const [rows, refs, opts] = await Promise.all([
        portalApi(`/api/certificate-templates/?status=${status}`),
        portalApi('/api/certificate-references/'),
        options ? Promise.resolve(options) : portalApi('/api/certificate-designs/options/'),
      ])
      setTemplates(rows)
      setReferences(refs)
      setOptions(opts)
    } catch (loadError) {
      setError(loadError.message)
    } finally {
      setLoading(false)
    }
  }, [statusTab, options])

  useEffect(() => { load() }, [statusTab]) // eslint-disable-line react-hooks/exhaustive-deps

  const visible = useMemo(() => templates.filter((template) => {
    if (category && template.categories.length && !template.categories.includes(category)) return false
    if (search.trim() && !`${template.name} ${template.description}`.toLowerCase().includes(search.trim().toLowerCase())) return false
    return true
  }), [templates, category, search])

  const act = async (template, action, message) => {
    try {
      await portalApi(`/api/certificate-templates/${template.id}/${action}/`, { method: 'POST', body: JSON.stringify({}) })
      say(message)
      load()
    } catch (actionError) {
      say(actionError.message, 'error')
    }
  }

  const loadCanvasOptions = async () => {
    if (canvasOptions) return canvasOptions
    const loaded = await portalApi('/api/certificate-canvas/options/')
    setCanvasOptions(loaded)
    return loaded
  }

  const edit = async (template) => {
    if (template.format !== 'canvas') { setEditing(template); return }
    try {
      await loadCanvasOptions()
      setCanvas({ template, design: template.design })
    } catch (openError) {
      say(openError.message, 'error')
    }
  }

  const rename = async (template) => {
    const next = window.prompt('Rename template', template.name)
    if (next === null || !next.trim() || next.trim() === template.name) return
    try {
      await portalApi(`/api/certificate-templates/${template.id}/`, { method: 'PATCH', body: JSON.stringify({ name: next.trim().slice(0, 120) }) })
      say('Template renamed.')
      load()
    } catch (renameError) {
      say(renameError.message, 'error')
    }
  }

  const remove = async (template) => {
    if (!window.confirm(`Delete the draft “${template.name}”? This cannot be undone.`)) return
    try {
      await portalApi(`/api/certificate-templates/${template.id}/`, { method: 'DELETE' })
      say(`“${template.name}” deleted.`)
      load()
    } catch (deleteError) {
      say(deleteError.message, 'error')
    }
  }

  const duplicate = async (template) => {
    try {
      const copy = await portalApi(`/api/certificate-templates/${template.id}/duplicate/`, { method: 'POST', body: JSON.stringify({}) })
      say(copy.reused ? `An unedited copy already exists — opening “${copy.name}”.` : `“${copy.name}” created as a draft.`)
      edit(copy)
      load()
    } catch (copyError) {
      say(copyError.message, 'error')
    }
  }

  const testPdf = async (template) => {
    try {
      saveBlob(await portalBlob(template.test_pdf_url), `${template.name}-test.pdf`)
    } catch (pdfError) {
      say(pdfError.message, 'error')
    }
  }

  if (canvas && canvasOptions) {
    return (
      <Suspense fallback={<div className="portal-loading-inline">Opening the editor…</div>}>
      <CanvasEditor
        key={canvas.template?.id || canvas.design?.meta?.design || 'new'}
        template={canvas.template}
        initialDesign={canvas.design}
        options={canvasOptions}
        say={say}
        onSaved={(saved) => setCanvas((current) => (current ? { ...current, template: saved } : current))}
        onClose={(saved) => { setCanvas(null); if (saved) load() }}
      />
      </Suspense>
    )
  }

  if (creating) {
    return (
      <NewTemplateGallery
        references={references}
        say={say}
        loadOptions={loadCanvasOptions}
        onReferencesChanged={load}
        onOpen={(template, design) => { setCreating(false); setCanvas({ template, design }); load() }}
        onClassic={() => { setCreating(false); setEditing({}) }}
        onClose={() => setCreating(false)}
      />
    )
  }

  if (editing && options) {
    return (
      <TemplateEditor
        key={editing.id || 'new'}
        template={editing.id ? editing : null}
        options={options}
        references={references}
        onReferencesChanged={load}
        say={say}
        onDuplicate={duplicate}
        onClose={(saved) => { setEditing(null); if (saved) load() }}
      />
    )
  }

  return (
    <section className="ct-library">
      <div className="ct-toolbar">
        <nav className="ct-tabs" aria-label="Template status">
          {STATUS_TABS.map(([key, label]) => <button key={key} type="button" className={statusTab === key ? 'active' : ''} onClick={() => setStatusTab(key)}>{label}</button>)}
        </nav>
        <div className="ct-toolbar-actions">
          <label className="portal-search"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search templates" /></label>
          <select className="hackathon-filter" value={category} onChange={(event) => setCategory(event.target.value)} aria-label="Filter by category">
            <option value="">All categories</option>
            {Object.entries(CATEGORY_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
          <button type="button" className="portal-primary-button" disabled={!options} onClick={() => setCreating(true)}><Plus size={16} /> New template</button>
        </div>
      </div>

      {error && <div className="portal-alert portal-alert-error" role="alert"><span>{error}</span></div>}
      {loading ? <div className="portal-loading-inline">Loading templates…</div> : visible.length === 0 ? (
        <div className="portal-empty"><strong>{statusTab === 'archived' ? 'No archived templates' : 'No templates yet'}</strong><p>Create one from a built-in design or from your own reference artwork. Published templates appear on the course, bootcamp and hackathon certificate screens.</p></div>
      ) : (
        <div className="ct-grid">
          {visible.map((template) => (
            <article key={template.id} className="ct-card">
              <button type="button" className="ct-thumb" onClick={() => setViewing(template)} aria-label={`Preview ${template.name}`}>
                <img src={`${template.preview_url}&size=thumb`} alt="" loading="lazy" />
              </button>
              <div className="ct-card-body">
                <div className="ct-card-head">
                  <h3>{template.name}</h3>
                  <StatusBadge status={STATUS_TONE[template.status]} label={template.status === 'archived' ? 'Archived' : template.status === 'published' ? 'Published' : 'Draft'} />
                </div>
                {template.description && <p>{template.description}</p>}
                <dl className="ct-meta">
                  <div><dt>Version</dt><dd>v{template.version}</dd></div>
                  <div><dt>Used for</dt><dd>{template.categories.map((key) => CATEGORY_LABELS[key]).join(', ') || 'All'}</dd></div>
                  <div><dt>Issued</dt><dd>{template.issued_count}</dd></div>
                  <div><dt>Design</dt><dd>{template.format === 'canvas' ? `Visual editor${template.design.meta?.source === 'reference' ? ' · from reference' : ''}` : template.reference ? 'Reference upload' : options?.builtins.find((item) => item.key === template.design.base)?.name || 'Built-in'}</dd></div>
                </dl>
                {template.status === 'draft' && template.publish_problems?.length > 0 && (
                  <p className="ct-problems" title={template.publish_problems.join('\n')}><AlertTriangle size={14} /> {template.publish_problems[0]}{template.publish_problems.length > 1 ? ` (+${template.publish_problems.length - 1} more)` : ''}</p>
                )}
                <div className="ct-card-actions">
                  {template.can_edit && template.status !== 'archived' && <button type="button" className="portal-secondary-button" onClick={() => edit(template)}><Pencil size={15} /> Edit</button>}
                  {template.can_edit && template.status !== 'archived' && <button type="button" className="portal-secondary-button" onClick={() => rename(template)}><Type size={15} /> Rename</button>}
                  <button type="button" className="portal-secondary-button" onClick={() => duplicate(template)}><Copy size={15} /> Duplicate</button>
                  <button type="button" className="portal-secondary-button" onClick={() => testPdf(template)}><Download size={15} /> Test PDF</button>
                  {template.can_edit && template.status === 'draft' && <button type="button" className="portal-primary-button" disabled={template.publish_problems?.length > 0} title={template.publish_problems?.join('\n') || ''} onClick={() => act(template, 'publish', `“${template.name}” is published and available on every certificate screen.`)}><Send size={15} /> Publish</button>}
                  {template.can_edit && template.status === 'published' && <button type="button" className="portal-secondary-button" onClick={() => act(template, 'unpublish', `“${template.name}” moved back to drafts. Certificates already issued are unchanged.`)}><EyeOff size={15} /> Unpublish</button>}
                  {template.can_edit && template.deletable && <button type="button" className="portal-secondary-button ct-danger" onClick={() => remove(template)}><Trash2 size={15} /> Delete</button>}
                  {template.can_edit && template.status !== 'archived' && <button type="button" className="portal-secondary-button" onClick={() => act(template, 'archive', `“${template.name}” archived. Certificates already issued with it are unchanged.`)}><Archive size={15} /> Archive</button>}
                  {template.can_edit && template.status === 'archived' && <button type="button" className="portal-secondary-button" onClick={() => act(template, 'restore', `“${template.name}” restored as a draft.`)}><RotateCcw size={15} /> Restore</button>}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      <ReferenceLibrary references={references} say={say} onChanged={load} />

      {viewing && (
        <div className="ct-modal" role="dialog" aria-modal="true" aria-label={`${viewing.name} preview`} onClick={() => setViewing(null)}>
          <figure onClick={(event) => event.stopPropagation()}>
            <button type="button" className="ct-modal-close" onClick={() => setViewing(null)} aria-label="Close preview"><X size={18} /></button>
            <img src={viewing.preview_url} alt={`${viewing.name} with sample details`} />
            <figcaption>{viewing.name} · v{viewing.version} · sample details</figcaption>
          </figure>
        </div>
      )}
    </section>
  )
}

function ReferenceUpload({ say, onUploaded, compact = false }) {
  const [busy, setBusy] = useState(false)
  const upload = async (file) => {
    if (!file) return
    const body = new FormData()
    body.append('file', file)
    setBusy(true)
    try {
      const reference = await portalApi('/api/certificate-references/', { method: 'POST', body })
      say(`Reference “${reference.name}” uploaded (${reference.orientation}, ${Math.round(reference.width_pt)} × ${Math.round(reference.height_pt)} pt).`)
      onUploaded?.(reference)
    } catch (uploadError) {
      say(uploadError.message, 'error')
    } finally {
      setBusy(false)
    }
  }
  return (
    <label className={`ct-upload${compact ? ' is-compact' : ''}`}>
      <input type="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" disabled={busy} onChange={(event) => { upload(event.target.files?.[0]); event.target.value = '' }} />
      <FileUp size={18} />
      <span><strong>{busy ? 'Uploading…' : 'Upload reference design'}</strong><small>PDF (one page), PNG or JPEG · up to 15 MB</small></span>
    </label>
  )
}

function ReferenceLibrary({ references, say, onChanged }) {
  const archive = async (reference) => {
    try {
      await portalApi(`/api/certificate-references/${reference.id}/archive/`, { method: 'POST', body: JSON.stringify({}) })
      say(`“${reference.name}” archived. The original file is kept for certificates that use it.`)
      onChanged()
    } catch (archiveError) {
      say(archiveError.message, 'error')
    }
  }
  const download = async (reference) => {
    try {
      saveBlob(await portalBlob(reference.file_url), reference.original_name)
    } catch (downloadError) {
      say(downloadError.message, 'error')
    }
  }
  return (
    <section className="ct-references">
      <div className="ct-section-head">
        <div><span className="portal-kicker">REFERENCE DESIGNS</span><h3>Uploaded artwork</h3></div>
        <ReferenceUpload say={say} onUploaded={onChanged} compact />
      </div>
      {references.length === 0 ? <p className="ct-muted">No reference designs yet. Upload your own certificate artwork to place student details on top of it.</p> : (
        <div className="ct-reference-grid">
          {references.map((reference) => (
            <article key={reference.id} className="ct-reference">
              <img src={reference.preview_url} alt="" loading="lazy" />
              <div>
                <strong>{reference.name}</strong>
                <small>{reference.kind.toUpperCase()} · {reference.orientation} · {Math.round(reference.width_pt)} × {Math.round(reference.height_pt)} pt</small>
                <div className="ct-reference-actions">
                  <button type="button" className="portal-small-button" onClick={() => download(reference)}><Download size={14} /> Original</button>
                  {reference.can_edit && <button type="button" className="portal-small-button" onClick={() => archive(reference)}><Archive size={14} /> Archive</button>}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  )
}

function TemplateEditor({ template, options, references, onReferencesChanged, say, onDuplicate, onClose }) {
  const [name, setName] = useState(template?.name || '')
  const [description, setDescription] = useState(template?.description || '')
  const [categories, setCategories] = useState(template?.categories?.length ? template.categories : options.categories)
  const [referenceId, setReferenceId] = useState(template?.reference?.id || null)
  const [design, setDesign] = useState(template?.design || options.defaults['classic-gold'].landscape)
  const [sampleName, setSampleName] = useState('Aanya Lakshmi Reddy')
  const [preview, setPreview] = useState('')
  const [previewError, setPreviewError] = useState('')
  const [rendering, setRendering] = useState(false)
  const [saving, setSaving] = useState(false)
  const [dragging, setDragging] = useState(null)
  const stageRef = useRef(null)
  const dragStart = useRef(null)
  const [showMarkers, setShowMarkers] = useState(true)
  const previewUrlRef = useRef('')
  const usingReference = Boolean(referenceId)
  const published = template?.status === 'published'

  const request = useMemo(() => ({ design, reference_id: referenceId, sample: { recipient_name: sampleName } }), [design, referenceId, sampleName])
  const debounced = useDebounced(dragging ? null : request, 450)

  useEffect(() => {
    if (!debounced) return undefined
    let cancelled = false
    setRendering(true)
    portalBlob('/api/certificate-templates/preview/', { method: 'POST', body: JSON.stringify(debounced) })
      .then((blob) => {
        if (cancelled) return
        const url = URL.createObjectURL(blob)
        if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current)
        previewUrlRef.current = url
        setPreview(url)
        setPreviewError('')
      })
      .catch((renderError) => { if (!cancelled) setPreviewError(renderError.message) })
      .finally(() => { if (!cancelled) setRendering(false) })
    return () => { cancelled = true }
  }, [debounced])

  useEffect(() => () => { if (previewUrlRef.current) URL.revokeObjectURL(previewUrlRef.current) }, [])

  const set = (path, value) => setDesign((current) => {
    const next = structuredClone(current)
    let target = next
    path.slice(0, -1).forEach((key) => { target[key] = target[key] || {}; target = target[key] })
    target[path[path.length - 1]] = value
    return next
  })

  const chooseBase = (base) => {
    // A new base brings its own colours, frame and layout; fonts and the chosen orientation stay.
    const fresh = structuredClone(options.defaults[base][design.orientation === 'portrait' ? 'portrait' : 'landscape'])
    // the institutional designs bring their own font pairing
    setDesign((current) => ({ ...fresh, fonts: isInstitutional(fresh) || isInstitutional(current) ? fresh.fonts : current.fonts, logo: current.logo, qr: current.qr }))
  }

  const chooseOrientation = (orientation) => {
    const fresh = structuredClone(options.defaults[design.base][orientation])
    setDesign((current) => ({ ...current, orientation, fields: fresh.fields }))
  }

  const chooseReference = (id) => {
    setReferenceId(id || null)
    if (!id) setDesign((current) => ({ ...current, background: 'builtin', reference: null, page_size: 'A4', border: options.defaults[current.base].landscape.border, decorations: options.defaults[current.base].landscape.decorations }))
  }

  // Drag a field's handle on the preview to move it; the PDF re-renders when it is dropped.
  // The handle sits beside its text (see handleStyle), so the drag keeps the grab offset, and a
  // press picks the nearest handle so neighbouring touch targets cannot grab the wrong field.
  const clampPosition = (value) => Math.round(Math.min(.98, Math.max(.02, value)) * 1000) / 1000
  const moveField = (key, x, y) => {
    set(['fields', key, 'x'], clampPosition(x))
    set(['fields', key, 'y'], clampPosition(y))
  }
  const onPointerDown = (event) => {
    const stage = stageRef.current
    if (!stage || !event.target.closest?.('.ct-marker')) return
    let nearest = null
    for (const marker of stage.querySelectorAll('.ct-marker')) {
      const r = marker.getBoundingClientRect()
      const distance = Math.hypot(event.clientX - (r.left + r.width / 2), event.clientY - (r.top + r.height / 2))
      if (!nearest || distance < nearest.distance) nearest = { key: marker.dataset.field, distance }
    }
    if (!nearest) return
    event.preventDefault()
    stage.setPointerCapture?.(event.pointerId)
    dragStart.current = { pointerX: event.clientX, pointerY: event.clientY, x: design.fields[nearest.key].x, y: design.fields[nearest.key].y }
    setDragging(nearest.key)
  }
  const onPointerMove = (event) => {
    if (!dragging || !stageRef.current || !dragStart.current) return
    const rect = stageRef.current.getBoundingClientRect()
    const start = dragStart.current
    moveField(dragging, start.x + (event.clientX - start.pointerX) / rect.width, start.y + (event.clientY - start.pointerY) / rect.height)
  }
  const endDrag = () => { dragStart.current = null; setDragging(null) }
  const onMarkerKey = (event, key) => {
    const step = event.shiftKey ? .02 : .005
    const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }
    if (!moves[event.key]) return
    event.preventDefault()
    moveField(key, design.fields[key].x + moves[event.key][0], design.fields[key].y + moves[event.key][1])
  }
  // Text fields: the handle sits just left of the field's box, in the margin beside the text.
  // Logo and QR code: just above the box. Neither covers printed text.
  const handleStyle = (key) => {
    const spec = design.fields[key]
    if (key === 'logo' || key === 'qr') return { left: `${spec.x * 100}%`, top: `${spec.y * 100}%` }
    const width = spec.w || .7
    const left = spec.align === 'left' ? spec.x : spec.align === 'right' ? spec.x - width : spec.x - width / 2
    return { left: `${Math.max(.025, left) * 100}%`, top: `${spec.y * 100}%` }
  }

  const save = async (andPublish = false) => {
    if (!name.trim()) { say('Give the template a name first.', 'error'); return }
    if (!categories.length) { say('Choose at least one category: courses, bootcamps or hackathons.', 'error'); return }
    setSaving(true)
    try {
      const body = JSON.stringify({ name, description, categories, design, reference_id: referenceId })
      const saved = template
        ? await portalApi(`/api/certificate-templates/${template.id}/`, { method: 'PATCH', body })
        : await portalApi('/api/certificate-templates/', { method: 'POST', body })
      if (andPublish && saved.status !== 'published') await portalApi(`/api/certificate-templates/${saved.id}/publish/`, { method: 'POST', body: JSON.stringify({}) })
      say(andPublish ? `“${saved.name}” saved and published.` : published ? `“${saved.name}” saved as version ${saved.version}. Published certificates keep their original design.` : `“${saved.name}” saved.`)
      onClose(true)
    } catch (saveError) {
      say(saveError.message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const testPdf = async () => {
    try {
      saveBlob(await portalBlob('/api/certificate-templates/preview/?as=pdf', { method: 'POST', body: JSON.stringify(request) }), `${name || 'certificate'}-test.pdf`)
    } catch (pdfError) {
      say(pdfError.message, 'error')
    }
  }

  const activeReferences = references.filter((reference) => !reference.is_archived)
  const portraitStage = usingReference
    ? (activeReferences.find((reference) => reference.id === referenceId)?.orientation === 'portrait')
    : design.orientation === 'portrait'

  return (
    <section className="ct-editor">
      <div className="ct-editor-head">
        <button type="button" className="portal-secondary-button" onClick={() => onClose(false)}><ArrowLeft size={16} /> Back to templates</button>
        <div className="ct-editor-head-actions">
          <button type="button" className="portal-secondary-button" onClick={testPdf}><Download size={15} /> Test PDF</button>
          <button type="button" className="portal-secondary-button" disabled={saving} onClick={() => save(false)}>{template ? 'Save changes' : 'Save draft'}</button>
          {!published && <button type="button" className="portal-primary-button" disabled={saving} onClick={() => save(true)}><Send size={15} /> Save &amp; publish</button>}
        </div>
      </div>
      {published && (
        <div className="ct-published-note" role="note">
          <strong>This template is published (v{template.version}).</strong>
          <span>Certificates already published keep the exact design they were issued with. Saving changes affects draft and future certificates only.</span>
          <button type="button" className="portal-small-button" onClick={() => onDuplicate(template)}><Copy size={14} /> Duplicate as a new draft instead</button>
        </div>
      )}

      <div className="ct-editor-grid">
        <form className="ct-form" onSubmit={(event) => { event.preventDefault(); save(false) }}>
          <fieldset>
            <legend>Template</legend>
            <label>Name<input value={name} maxLength={120} onChange={(event) => setName(event.target.value)} placeholder="e.g. Hackathon Winner — Gold" /></label>
            <label>Description<input value={description} maxLength={300} onChange={(event) => setDescription(event.target.value)} placeholder="Where this design should be used" /></label>
            <div className="ct-checks" role="group" aria-label="Used for">
              {options.categories.map((key) => (
                <label key={key}><input type="checkbox" checked={categories.includes(key)} onChange={(event) => setCategories((current) => event.target.checked ? [...current, key] : current.filter((item) => item !== key))} />{CATEGORY_LABELS[key]}</label>
              ))}
            </div>
          </fieldset>

          <fieldset>
            <legend>Background</legend>
            <div className="ct-segment" role="radiogroup" aria-label="Background">
              <button type="button" role="radio" aria-checked={!usingReference} className={!usingReference ? 'active' : ''} onClick={() => chooseReference(null)}>Built-in design</button>
              <button type="button" role="radio" aria-checked={usingReference} className={usingReference ? 'active' : ''} onClick={() => chooseReference(activeReferences[0]?.id || null)} disabled={!activeReferences.length}>Reference upload</button>
            </div>
            {!usingReference ? (
              <div className="ct-base-grid">
                {options.builtins.map((item) => (
                  <button key={item.key} type="button" className={design.base === item.key ? 'selected' : ''} onClick={() => chooseBase(item.key)}>
                    <img src={`/api/certificate-designs/builtin/${item.key}/preview.png`} alt="" loading="lazy" />
                    <span>{item.name}</span>
                  </button>
                ))}
              </div>
            ) : (
              <label>Reference design
                <select value={referenceId || ''} onChange={(event) => chooseReference(Number(event.target.value))}>
                  {activeReferences.map((reference) => <option key={reference.id} value={reference.id}>{reference.name} · {reference.kind.toUpperCase()} · {reference.orientation}</option>)}
                </select>
              </label>
            )}
            <ReferenceUpload say={say} compact onUploaded={(reference) => { onReferencesChanged(); setReferenceId(reference.id) }} />
          </fieldset>

          <fieldset>
            <legend>Page</legend>
            <div className="ct-row">
              <label>Orientation
                <select value={design.orientation} disabled={usingReference} onChange={(event) => chooseOrientation(event.target.value)}>
                  <option value="landscape">Landscape</option><option value="portrait">Portrait</option>
                </select>
              </label>
              <label>Page size
                <select value={usingReference ? 'reference' : design.page_size} disabled={usingReference} onChange={(event) => set(['page_size'], event.target.value)}>
                  {usingReference && <option value="reference">Same as the reference</option>}
                  <option value="A4">A4</option><option value="Letter">US Letter</option>
                </select>
              </label>
            </div>
            {usingReference && <p className="ct-muted">The page keeps the reference’s own size and proportions.</p>}
          </fieldset>

          <fieldset>
            <legend>Colours &amp; frame</legend>
            <div className="ct-colors">
              {Object.entries(COLOR_LABELS).map(([key, label]) => (
                <label key={key}><input type="color" value={design.colors[key] || '#102A52'} onChange={(event) => set(['colors', key], event.target.value.toUpperCase())} />{label}</label>
              ))}
            </div>
            {isInstitutional(design) ? (
              <p className="ct-muted">This design has its own frame and ornaments. Colours and fonts can be changed; the border style is part of the design.</p>
            ) : (<>
            <div className="ct-row">
              <label>Border<select value={design.border} onChange={(event) => set(['border'], event.target.value)}>{options.borders.map((key) => <option key={key} value={key}>{BORDER_LABELS[key]}</option>)}</select></label>
              <label>Decoration<select value={design.decorations.pattern} onChange={(event) => set(['decorations', 'pattern'], event.target.value)}>{options.patterns.map((key) => <option key={key} value={key}>{PATTERN_LABELS[key]}</option>)}</select></label>
            </div>
            <div className="ct-checks">
              <label><input type="checkbox" checked={design.decorations.corners} onChange={(event) => set(['decorations', 'corners'], event.target.checked)} />Corner flourishes</label>
              <label><input type="checkbox" checked={design.decorations.seal} onChange={(event) => set(['decorations', 'seal'], event.target.checked)} />SLTC seal</label>
            </div>
            </>)}
            <div className="ct-checks">
              <label><input type="checkbox" checked={design.logo} onChange={(event) => set(['logo'], event.target.checked)} />{isInstitutional(design) ? 'Logos' : 'SLTC logo'}</label>
              <label><input type="checkbox" checked={design.qr} onChange={(event) => set(['qr'], event.target.checked)} />Verification QR</label>
            </div>
          </fieldset>

          <fieldset>
            <legend>Typography</legend>
            {[['title', 'Certificate title'], ['name', 'Student name'], ['body', 'Body text'], ['accent', '“Presented to” line']].map(([role, label]) => (
              <label key={role}>{label}
                <select value={design.fonts[role]} onChange={(event) => set(['fonts', role], event.target.value)}>
                  {options.fonts[role].map((item) => <option key={item.key} value={item.key}>{item.label}</option>)}
                </select>
              </label>
            ))}
          </fieldset>

          <fieldset>
            <legend>Fields &amp; placement</legend>
            <p className="ct-muted">Drag a gold handle on the preview (hover or focus it to see its field; arrow keys nudge it), or set positions here as a percent of the page from the left and top.</p>
            <div className="ct-fields">
              {designFields(options, design).map((key) => {
                const spec = design.fields[key]
                const isBox = key === 'logo' || key === 'qr'
                return (
                  <div key={key} className={`ct-field${spec.visible ? '' : ' is-hidden'}`}>
                    <label className="ct-field-name"><input type="checkbox" checked={spec.visible} onChange={(event) => set(['fields', key, 'visible'], event.target.checked)} />{fieldLabel(key, design)}</label>
                    <label>Left %<input type="number" min="2" max="98" step="0.5" value={Math.round(spec.x * 1000) / 10} onChange={(event) => set(['fields', key, 'x'], Number(event.target.value) / 100)} /></label>
                    <label>Top %<input type="number" min="2" max="98" step="0.5" value={Math.round(spec.y * 1000) / 10} onChange={(event) => set(['fields', key, 'y'], Number(event.target.value) / 100)} /></label>
                    {isBox
                      ? <label>Size %<input type="number" min="4" max="30" step="0.5" value={Math.round(spec.size * 1000) / 10} onChange={(event) => set(['fields', key, 'size'], Number(event.target.value) / 100)} /></label>
                      : <label>Size pt<input type="number" min={options.min_sizes[key]} max={options.max_sizes[key]} step="0.5" value={spec.size} onChange={(event) => set(['fields', key, 'size'], Number(event.target.value))} /></label>}
                    {!isBox && 'w' in spec && <label>Width %<input type="number" min="15" max="96" step="1" value={Math.round(spec.w * 100)} onChange={(event) => set(['fields', key, 'w'], Number(event.target.value) / 100)} /></label>}
                    {!isBox && key !== 'signatures' && (
                      <label>Align<select value={spec.align} onChange={(event) => set(['fields', key, 'align'], event.target.value)}><option value="center">Centre</option><option value="left">Left</option><option value="right">Right</option></select></label>
                    )}
                  </div>
                )
              })}
            </div>
          </fieldset>
        </form>

        <aside className="ct-preview">
          <div className="ct-preview-head">
            <div><span className="portal-kicker">PREVIEW</span><strong>Exactly as the PDF prints</strong></div>
            <div className="ct-preview-tools">
              <label className="ct-sample">Sample name<input value={sampleName} maxLength={120} onChange={(event) => setSampleName(event.target.value)} /></label>
              <label className="ct-marker-toggle"><input type="checkbox" checked={showMarkers} onChange={(event) => setShowMarkers(event.target.checked)} />Show field handles</label>
            </div>
          </div>
          <div
            ref={stageRef}
            className={`ct-stage${portraitStage ? ' is-portrait' : ''}${rendering ? ' is-rendering' : ''}`}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={endDrag}
            onPointerCancel={endDrag}
          >
            {preview ? <img src={preview} alt="Certificate preview with sample details" draggable={false} /> : <div className="ct-stage-empty"><ImageUp size={22} /> Rendering preview…</div>}
            {preview && showMarkers && designFields(options, design).filter((key) => design.fields[key].visible && (key !== 'logo' || design.logo) && (key !== 'qr' || design.qr)).map((key) => (
              <button
                key={key}
                type="button"
                data-field={key}
                className={`ct-marker ${key === 'logo' || key === 'qr' ? 'is-box' : 'is-text'}${dragging === key ? ' is-dragging' : ''}`}
                style={handleStyle(key)}
                onKeyDown={(event) => onMarkerKey(event, key)}
                aria-label={`Move ${fieldLabel(key, design)} (drag, or use the arrow keys)`}
                title={fieldLabel(key, design)}
              ><Eye size={11} aria-hidden="true" /><span>{fieldLabel(key, design)}</span></button>
            ))}
          </div>
          {previewError && <p className="portal-error" role="alert">{previewError}</p>}
          <p className="ct-muted">The QR code appears when the server’s SITE_URL is set. Student names shrink to fit their line and wrap rather than clip.</p>
        </aside>
      </div>
    </section>
  )
}

// ---------------------------------------------------------------- new template: designs and reference variations

function NewTemplateGallery({ references, say, loadOptions, onReferencesChanged, onOpen, onClassic, onClose }) {
  const [options, setOptions] = useState(null)
  const [error, setError] = useState('')
  const [opening, setOpening] = useState('')
  const [generating, setGenerating] = useState(null)
  const [variations, setVariations] = useState(null) // { reference, templates, extraction }
  const [sample, setSample] = useState('standard')

  useEffect(() => {
    loadOptions().then(setOptions).catch((loadError) => setError(loadError.message))
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const openDesign = async (design) => {
    setOpening(design.key)
    try {
      const doc = await portalApi(`/api/certificate-canvas/designs/${design.key}/`)
      onOpen(null, doc)
    } catch (openError) {
      say(openError.message, 'error')
    } finally {
      setOpening('')
    }
  }

  const generate = async (reference) => {
    setGenerating(reference.id)
    try {
      const result = await portalApi(`/api/certificate-references/${reference.id}/generate/`, { method: 'POST', body: JSON.stringify({}) })
      setVariations({ reference, ...result })
      say(`${result.templates.length} editable drafts created from “${reference.name}”.`)
    } catch (generateError) {
      say(generateError.message, 'error')
    } finally {
      setGenerating(null)
    }
  }

  const activeReferences = references.filter((reference) => !reference.is_archived)

  if (variations) {
    const extraction = variations.extraction || {}
    return (
      <section className="cv-gallery">
        <div className="ct-editor-head">
          <button type="button" className="portal-secondary-button" onClick={() => setVariations(null)}><ArrowLeft size={16} /> Back</button>
          <div><span className="portal-kicker">FROM YOUR REFERENCE</span><h3>Choose a variation of “{variations.reference.name}”</h3></div>
        </div>
        <div className="cv-extraction-summary">
          <strong>What was taken from the upload</strong>
          <ul>
            {Object.entries(extraction).filter(([key]) => key !== 'notes').map(([key, value]) => <li key={key}>{key.replace(/_/g, ' ')}: <strong>{String(value)}</strong></li>)}
            {(extraction.notes || []).map((note) => <li key={note}>{note}</li>)}
          </ul>
          <small className="ct-muted">The original file is kept unchanged. Each variation is a separate draft you can edit element by element; artwork that could not be separated stays as one locked background layer.</small>
        </div>
        <div className="cv-gallery-grid">
          {variations.templates.map((template) => (
            <button key={template.id} type="button" className="cv-design-card" onClick={() => onOpen(template, template.design)}>
              <figure><img src={`${template.preview_url}&size=thumb`} alt="" loading="lazy" /></figure>
              <div>
                <span className="cv-badge">{template.variation_label || 'Variation'}</span>
                <strong>{template.name}</strong>
                <small>{template.publish_problems?.length ? `Needs attention: ${template.publish_problems[0]}` : 'Ready to publish · QR code, certificate ID and name in place'}</small>
              </div>
            </button>
          ))}
        </div>
      </section>
    )
  }

  return (
    <section className="cv-gallery">
      <div className="ct-editor-head">
        <button type="button" className="portal-secondary-button" onClick={onClose}><ArrowLeft size={16} /> Templates</button>
        <div><span className="portal-kicker">NEW TEMPLATE</span><h3>Start from a design</h3></div>
      </div>
      {error && <div className="portal-alert portal-alert-error" role="alert"><span>{error}</span></div>}
      <div className="cv-gallery-actions">
        <p className="ct-muted">Every design opens in the visual editor with independent, editable elements, the verification QR code and the certificate ID.</p>
        <label className="cv-mode"><span>Preview with</span>
          <select value={sample} onChange={(event) => setSample(event.target.value)}>
            <option value="standard">Sample details</option>
            <option value="long">Long names &amp; titles</option>
          </select>
        </label>
      </div>
      {!options ? <div className="portal-loading-inline">Loading designs…</div> : (
        <div className="cv-gallery-grid">
          {options.designs.map((design) => (
            <button key={design.key} type="button" className="cv-design-card" onClick={() => openDesign(design)} disabled={Boolean(opening)}>
              <figure><img src={`${design.preview_url}?size=thumb${sample === 'long' ? '&sample=long' : ''}`} alt={`${design.label} certificate preview`} loading="lazy" /></figure>
              <div>
                <strong>{opening === design.key ? 'Opening…' : design.label}</strong>
                <small>{design.description}</small>
              </div>
            </button>
          ))}
        </div>
      )}

      <section className="ct-references">
        <div className="ct-section-head">
          <div><span className="portal-kicker">FROM A REFERENCE</span><h3>Turn your own certificate into editable designs</h3></div>
          <ReferenceUpload say={say} onUploaded={() => onReferencesChanged()} compact />
        </div>
        <p className="ct-muted">Upload a PDF, PNG or JPEG. Its text, logos and colours are separated into layers and three variations are generated: as uploaded, modernised and premium.</p>
        {activeReferences.length === 0 ? <p className="ct-muted">No reference designs uploaded yet.</p> : (
          <div className="ct-reference-grid">
            {activeReferences.map((reference) => (
              <article key={reference.id} className="ct-reference">
                <img src={reference.preview_url} alt="" loading="lazy" />
                <div>
                  <strong>{reference.name}</strong>
                  <small>{reference.kind.toUpperCase()} · {reference.orientation}</small>
                  <div className="ct-reference-actions">
                    <button type="button" className="portal-small-button" disabled={generating !== null} onClick={() => generate(reference)}>
                      <Wand2 size={14} /> {generating === reference.id ? 'Analysing…' : 'Generate variations'}
                    </button>
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <p className="ct-muted"><Sparkles size={14} /> Prefer the earlier form-based layouts? <button type="button" className="ct-link-button" onClick={onClassic}>Use the classic template form</button>.</p>
    </section>
  )
}
