import { useCallback, useState } from 'react'
import { ArrowDown, ArrowRight, ArrowUp, BookOpen, ClipboardList, Download, ExternalLink, FileText, FileUp, Link2, ListChecks, Pencil, Plus, Trash2, Upload } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import StatusBadge from '../StatusBadge.jsx'
import { EmptyPanel, Linkified, MODULE_STATUSES, ProgressBar, courseDates, eligibilityLabel, fileSize, jsonBody, moduleBadgeStatus, useCourseAction, useCourseData, useRefreshOnReturn } from './courseUtils.jsx'
import { CurriculumImportPreview, CurriculumPdfPicker, choicesFor, importCurriculum, importMessage } from './CurriculumPdfImport.jsx'

const MATERIAL_EXTENSIONS = ['.pdf', '.ppt', '.pptx', '.doc', '.docx', '.xls', '.xlsx', '.zip', '.csv', '.txt', '.md', '.py', '.ipynb', '.png', '.jpg', '.jpeg', '.webp']

export function MaterialRow({ material, onDelete, busy }) {
  const isFile = material.kind === 'file'
  return (
    <li className="course-material-row">
      <span className="course-material-icon">{isFile ? <FileText size={16} /> : <Link2 size={16} />}</span>
      <div>
        <strong>{material.title}</strong>
        <small>{isFile ? [material.original_name, fileSize(material.file_size)].filter(Boolean).join(' · ') : material.url}</small>
        {material.description && <small>{material.description}</small>}
      </div>
      <a className="portal-small-button course-material-open" href={material.download_url} target={isFile ? undefined : '_blank'} rel="noreferrer noopener">
        {isFile ? <><Download size={14} /> Download</> : <><ExternalLink size={14} /> Open</>}
      </a>
      {onDelete && <button type="button" className="portal-small-button portal-danger-button" disabled={busy} onClick={() => onDelete(material)} aria-label={`Delete ${material.title}`}><Trash2 size={14} /></button>}
    </li>
  )
}

function ModuleForm({ initial, busy, onSubmit, onCancel, submitLabel }) {
  const [title, setTitle] = useState(initial?.title || '')
  const [summary, setSummary] = useState(initial?.summary || '')
  const [topics, setTopics] = useState((initial?.topics || []).join('\n'))
  return (
    <form className="course-inline-form" onSubmit={(event) => {
      event.preventDefault()
      onSubmit({ title: title.trim(), summary: summary.trim(), topics: topics.split(/\r?\n/).map((topic) => topic.trim()).filter(Boolean) })
    }}>
      <label>Module title<input required maxLength={180} value={title} onChange={(event) => setTitle(event.target.value)} placeholder="e.g. Module 1 · HTML & CSS foundations" /></label>
      <label>What this module covers<textarea rows={2} value={summary} onChange={(event) => setSummary(event.target.value)} placeholder="A short overview for students." /></label>
      <label>Topics <span className="course-field-hint">One per line</span><textarea rows={3} value={topics} onChange={(event) => setTopics(event.target.value)} placeholder={'Semantic HTML\nFlexbox and Grid'} /></label>
      <div className="course-inline-actions">
        {onCancel && <button type="button" className="portal-secondary-button" onClick={onCancel}>Cancel</button>}
        <button type="submit" className="portal-primary-button" disabled={busy || !title.trim()}>{submitLabel}</button>
      </div>
    </form>
  )
}

function MaterialForm({ modules, busy, onSubmit }) {
  const [kind, setKind] = useState('file')
  const [title, setTitle] = useState('')
  const [moduleId, setModuleId] = useState('')
  const [description, setDescription] = useState('')
  const [url, setUrl] = useState('')
  const [file, setFile] = useState(null)
  const [error, setError] = useState('')
  const [inputKey, setInputKey] = useState(0)

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    let body
    if (kind === 'file') {
      if (!file) { setError('Choose a file to upload.'); return }
      const extension = `.${file.name.split('.').pop()}`.toLowerCase()
      if (!MATERIAL_EXTENSIONS.includes(extension)) { setError('Upload PDF, slides, documents, spreadsheets, ZIP, notebooks, text, or images.'); return }
      if (file.size > 25 * 1024 * 1024) { setError('Materials must be 25 MB or smaller.'); return }
      body = new FormData()
      body.append('file', file)
      body.append('title', title.trim())
      body.append('description', description.trim())
      if (moduleId) body.append('module', moduleId)
    } else {
      if (!/^https?:\/\/\S+$/i.test(url.trim())) { setError('Enter a full link starting with http:// or https://.'); return }
      if (!title.trim()) { setError('Give this link a title.'); return }
      body = JSON.stringify({ title: title.trim(), url: url.trim(), description: description.trim(), module: moduleId || null })
    }
    const done = await onSubmit(body)
    if (done) { setTitle(''); setDescription(''); setUrl(''); setFile(null); setInputKey((key) => key + 1) }
  }

  return (
    <form className="course-inline-form course-material-form" onSubmit={submit}>
      <div className="course-segmented" role="tablist" aria-label="Material type">
        <button type="button" role="tab" aria-selected={kind === 'file'} className={kind === 'file' ? 'active' : ''} onClick={() => setKind('file')}><Upload size={15} /> Upload file</button>
        <button type="button" role="tab" aria-selected={kind === 'link'} className={kind === 'link' ? 'active' : ''} onClick={() => setKind('link')}><Link2 size={15} /> Add link</button>
      </div>
      <div className="course-form-grid">
        <label>Title {kind === 'file' && <span className="course-field-hint">Defaults to the file name</span>}<input maxLength={180} value={title} onChange={(event) => setTitle(event.target.value)} placeholder={kind === 'file' ? 'e.g. Week 1 slides' : 'e.g. MDN reference'} /></label>
        <label>Module<select value={moduleId} onChange={(event) => setModuleId(event.target.value)}><option value="">General course material</option>{modules.map((module, index) => <option key={module.id} value={module.id}>Module {index + 1} · {module.title}</option>)}</select></label>
        {kind === 'file'
          ? <label className="course-form-wide">File <span className="course-field-hint">PDF, slides, docs, sheets, ZIP, notebooks, text or images · up to 25 MB</span><input key={inputKey} type="file" accept={MATERIAL_EXTENSIONS.join(',')} onChange={(event) => setFile(event.target.files?.[0] || null)} /></label>
          : <label className="course-form-wide">Link<input type="url" value={url} onChange={(event) => setUrl(event.target.value)} placeholder="https://" /></label>}
        <label className="course-form-wide">Note for students <span className="course-field-hint">Optional</span><input maxLength={300} value={description} onChange={(event) => setDescription(event.target.value)} /></label>
      </div>
      {error && <p className="portal-error" role="alert">{error}</p>}
      <div className="course-inline-actions"><button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Saving…' : kind === 'file' ? 'Upload material' : 'Add link'}</button></div>
    </form>
  )
}

export default function CourseCurriculum({ course, isLead, notify, onCourseChanged, onOpenModule }) {
  const modules = useCourseData(`/api/courses/${course.id}/modules/`)
  const reloadModules = modules.reload
  useRefreshOnReturn(useCallback(() => reloadModules({ quiet: true }), [reloadModules]), !isLead)
  const materials = useCourseData(`/api/courses/${course.id}/materials/`)
  const [busy, run] = useCourseAction(notify)
  const [editingId, setEditingId] = useState(null)
  const [adding, setAdding] = useState(false)
  const [importing, setImporting] = useState(false)
  const [pdf, setPdf] = useState(null)

  const moduleList = modules.data || []
  const materialList = materials.data || []
  const materialsFor = (moduleId) => materialList.filter((material) => (material.module || null) === moduleId)
  const general = materialsFor(null)
  const completed = moduleList.filter((module) => module.completed).length

  const move = async (index, direction) => {
    const order = moduleList.map((module) => module.id)
    const target = index + direction
    if (target < 0 || target >= order.length) return
    ;[order[index], order[target]] = [order[target], order[index]]
    const result = await run(() => portalApi(`/api/courses/${course.id}/modules/reorder/`, { method: 'POST', ...jsonBody({ order }) }))
    if (result.ok) modules.setData(result.result)
  }

  const removeModule = async (module) => {
    if (!window.confirm(`Delete "${module.title}"? Its materials stay in the course as general materials.`)) return
    const result = await run(() => portalApi(`/api/course-modules/${module.id}/`, { method: 'DELETE' }), 'Module deleted.')
    if (result.ok) { modules.reload({ quiet: true }); materials.reload({ quiet: true }); onCourseChanged?.() }
  }

  const removeMaterial = async (material) => {
    if (!window.confirm(`Delete "${material.title}"? Students will no longer see it.`)) return
    const result = await run(() => portalApi(`/api/course-materials/${material.id}/`, { method: 'DELETE' }), 'Material deleted.')
    if (result.ok) { materials.reload({ quiet: true }); onCourseChanged?.() }
  }

  const existing = { modules: moduleList.length, tasks: course.stats?.tasks || 0 }
  const closeImport = () => { setImporting(false); setPdf(null) }

  const runImport = async () => {
    const result = await run(() => importCurriculum(course.id, pdf.result, pdf.file, pdf.choices))
    if (!result.ok) return
    const message = importMessage(result.result, pdf.choices)
    if (result.result.error) notify.error(message)
    else notify.success(message)
    closeImport()
    modules.reload({ quiet: true })
    materials.reload({ quiet: true })
    onCourseChanged?.()
  }

  if (modules.loading || materials.loading) return <div className="portal-loading-inline">Loading curriculum…</div>
  if (modules.error || materials.error) return <EmptyPanel title="Curriculum unavailable" detail={modules.error || materials.error} />

  if (!isLead) {
    return (
      <div className="course-panel-stack">
        <section className="course-section">
          <span className="portal-kicker">ABOUT THIS COURSE</span>
          <h3>Course details</h3>
          <p className="course-prose">{course.description}</p>
          <dl className="course-facts">
            <div><dt>Instructor</dt><dd>{course.instructor_detail?.full_name || 'To be announced'}</dd></div>
            <div><dt>Duration</dt><dd>{courseDates(course)}</dd></div>
            <div><dt>Assigned to</dt><dd>{eligibilityLabel(course)}</dd></div>
          </dl>
        </section>
        <section className="course-section">
          <div className="course-section-heading">
            <div><span className="portal-kicker">CURRICULUM</span><h3>What you will learn</h3></div>
            {moduleList.length > 0 && <div className="course-section-meter"><span>{completed} of {moduleList.length} modules done</span><ProgressBar value={(100 * completed) / moduleList.length} label="Modules completed" /></div>}
          </div>
          {moduleList.length === 0 ? <EmptyPanel icon={BookOpen} title="Curriculum coming soon" detail="Your instructor has not published the modules yet." /> : (
            <ol className="course-module-list">
              {moduleList.map((module, index) => {
                const progress = module.progress || { status: 'no_activities', required_total: 0, completed_count: 0, pending_count: 0, task_total: 0, test_total: 0 }
                const percent = progress.required_total ? (100 * progress.completed_count) / progress.required_total : 0
                return (
                <li key={module.id} className={`course-module-card${module.completed ? ' is-complete' : ''}`}>
                  <div className="course-module-head">
                    <span className="course-module-number">{String(index + 1).padStart(2, '0')}</span>
                    <div><h4>{module.title}</h4>{module.summary && <p>{module.summary}</p>}</div>
                    <StatusBadge className="course-tag" status={moduleBadgeStatus(progress.status)} label={MODULE_STATUSES[progress.status]} />
                  </div>
                  <div className="module-progress-row">
                    <span className="module-progress-counts">
                      <span><ListChecks size={14} aria-hidden="true" /> {progress.task_total} task{progress.task_total === 1 ? '' : 's'}</span>
                      <span><ClipboardList size={14} aria-hidden="true" /> {progress.test_total} test{progress.test_total === 1 ? '' : 's'}</span>
                      {progress.required_total > 0 && <span><strong>{progress.completed_count}</strong> of {progress.required_total} done</span>}
                    </span>
                    {progress.required_total > 0 && <ProgressBar value={percent} label={`${module.title} progress`} />}
                    <button type="button" className="portal-primary-button module-open-button" onClick={() => onOpenModule?.(module.id)}>
                      {module.completed ? 'View tasks & submissions' : 'View tasks & complete'} <ArrowRight size={15} />
                    </button>
                  </div>
                  {progress.status === 'no_activities' && <p className="module-empty-note">{progress.message || 'No learning activities have been assigned to this module yet. Please wait for your Lead to publish the required activities.'}</p>}
                  {module.topics.length > 0 && <div className="course-topic-chips">{module.topics.map((topic) => <span key={topic}>{topic}</span>)}</div>}
                  {materialsFor(module.id).length > 0 && <ul className="course-material-list">{materialsFor(module.id).map((material) => <MaterialRow key={material.id} material={material} />)}</ul>}
                </li>
                )
              })}
            </ol>
          )}
        </section>
        {(general.length > 0 || course.resources?.length > 0) && (
          <section className="course-section">
            <span className="portal-kicker">STUDY MATERIALS</span>
            <h3>Course materials</h3>
            <ul className="course-material-list">
              {general.map((material) => <MaterialRow key={material.id} material={material} />)}
              {(course.resources || []).map((link) => <MaterialRow key={link} material={{ id: link, kind: 'link', title: 'Reference link', url: link, download_url: link }} />)}
            </ul>
          </section>
        )}
      </div>
    )
  }

  return (
    <div className="course-panel-stack">
      <section className="course-section">
        <div className="course-section-heading">
          <div><span className="portal-kicker">UPLOAD CURRICULUM</span><h3>Modules</h3><p>Students see modules in this order. A module is completed automatically once its published, required tasks and tests are done.</p></div>
          {!adding && !importing && (
            <div className="course-row-actions">
              <button type="button" className="portal-secondary-button" onClick={() => setImporting(true)}><FileUp size={16} /> Import from PDF</button>
              <button type="button" className="portal-primary-button" onClick={() => setAdding(true)}><Plus size={16} /> Add module</button>
            </div>
          )}
        </div>
        {importing && (
          <div className="course-inline-form course-pdf-import">
            <CurriculumPdfPicker disabled={busy} onRead={(result, file) => setPdf({ result, file, choices: choicesFor(result, existing) })} />
            {pdf && (
              <CurriculumImportPreview
                result={pdf.result}
                file={pdf.file}
                choices={pdf.choices}
                onChange={(choices) => setPdf((current) => ({ ...current, choices }))}
                startsOn={course.starts_on}
                existing={existing}
              />
            )}
            <p className="course-muted">The course name and description stay as they are. To fill them from a PDF, use Edit Course.</p>
            <div className="course-inline-actions">
              <button type="button" className="portal-secondary-button" onClick={closeImport}>Cancel</button>
              <button type="button" className="portal-primary-button" disabled={busy || !pdf || !(pdf.choices.modules || pdf.choices.tasks || pdf.choices.attach)} onClick={runImport}>
                {busy ? 'Adding…' : 'Add to course'}
              </button>
            </div>
          </div>
        )}
        {adding && <ModuleForm busy={busy} submitLabel="Add module" onCancel={() => setAdding(false)} onSubmit={async (payload) => {
          const result = await run(() => portalApi(`/api/courses/${course.id}/modules/`, { method: 'POST', ...jsonBody(payload) }), 'Module added.')
          if (result.ok) { setAdding(false); modules.reload({ quiet: true }); onCourseChanged?.() }
        }} />}
        {moduleList.length === 0 && !adding ? <EmptyPanel icon={BookOpen} title="No modules yet" detail="Add the first module, or import a curriculum PDF to fill in every week at once." /> : (
          <ol className="course-module-list">
            {moduleList.map((module, index) => (
              <li key={module.id} className="course-module-card">
                {editingId === module.id ? (
                  <ModuleForm initial={module} busy={busy} submitLabel="Save module" onCancel={() => setEditingId(null)} onSubmit={async (payload) => {
                    const result = await run(() => portalApi(`/api/course-modules/${module.id}/`, { method: 'PATCH', ...jsonBody(payload) }), 'Module updated.')
                    if (result.ok) { setEditingId(null); modules.reload({ quiet: true }) }
                  }} />
                ) : (
                  <>
                    <div className="course-module-head">
                      <span className="course-module-number">{String(index + 1).padStart(2, '0')}</span>
                      <div><h4>{module.title}</h4>{module.summary && <p>{module.summary}</p>}</div>
                      <div className="course-row-actions">
                        <button type="button" className="portal-small-button" disabled={busy || index === 0} onClick={() => move(index, -1)} aria-label="Move module up"><ArrowUp size={14} /></button>
                        <button type="button" className="portal-small-button" disabled={busy || index === moduleList.length - 1} onClick={() => move(index, 1)} aria-label="Move module down"><ArrowDown size={14} /></button>
                        <button type="button" className="portal-small-button" onClick={() => setEditingId(module.id)} aria-label={`Edit ${module.title}`}><Pencil size={14} /></button>
                        <button type="button" className="portal-small-button portal-danger-button" disabled={busy} onClick={() => removeModule(module)} aria-label={`Delete ${module.title}`}><Trash2 size={14} /></button>
                      </div>
                    </div>
                    {module.topics.length > 0 && <div className="course-topic-chips">{module.topics.map((topic) => <span key={topic}>{topic}</span>)}</div>}
                    {materialsFor(module.id).length > 0 && <ul className="course-material-list">{materialsFor(module.id).map((material) => <MaterialRow key={material.id} material={material} busy={busy} onDelete={removeMaterial} />)}</ul>}
                  </>
                )}
              </li>
            ))}
          </ol>
        )}
      </section>

      <section className="course-section">
        <span className="portal-kicker">UPLOAD MATERIALS</span>
        <h3>Add study material</h3>
        <MaterialForm modules={moduleList} busy={busy} onSubmit={async (body) => {
          const result = await run(() => portalApi(`/api/courses/${course.id}/materials/`, { method: 'POST', body }), 'Material added.')
          if (result.ok) { materials.reload({ quiet: true }); onCourseChanged?.() }
          return result.ok
        }} />
        <h4 className="course-subheading">General course materials</h4>
        {general.length === 0 && !(course.resources?.length) ? <p className="course-muted">Materials not linked to a module appear here.</p> : (
          <ul className="course-material-list">
            {general.map((material) => <MaterialRow key={material.id} material={material} busy={busy} onDelete={removeMaterial} />)}
            {(course.resources || []).map((link) => <li key={link} className="course-material-row"><span className="course-material-icon"><Link2 size={16} /></span><div><strong>Quick reference link</strong><small><Linkified text={link} /></small></div></li>)}
          </ul>
        )}
      </section>
    </div>
  )
}
