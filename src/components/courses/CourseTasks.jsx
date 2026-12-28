import { useEffect, useMemo, useState } from 'react'
import { ArrowLeft, ChevronDown, ChevronUp, CircleCheck, ExternalLink, FileVideo, Image as ImageGlyph, Link2, ListChecks, Paperclip, Pencil, Plus, Trash2, Upload, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import StatusBadge from '../StatusBadge.jsx'
import {
  EmptyPanel, Linkified, TASK_STATES, dateLabel, fileSize, fromLocalInput, jsonBody, moduleName, toLocalInput,
  useCourseAction, useCourseData,
} from './courseUtils.jsx'

const IMAGE_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp']
const VIDEO_EXTENSIONS = ['.mp4', '.mov', '.webm']
const IMAGE_LIMIT = 10 * 1024 * 1024
const VIDEO_LIMIT = 50 * 1024 * 1024

function extensionOf(name) {
  const match = /\.[^.]+$/.exec(name || '')
  return match ? match[0].toLowerCase() : ''
}

export function acceptedLabel(task) {
  return [task.accepts_images && 'Screenshots', task.accepts_videos && 'Videos', task.accepts_links && 'Link'].filter(Boolean).join(' · ')
}

export function dueLabel(task) {
  const due = new Date(task.due_at)
  const diff = due.getTime() - Date.now()
  if (diff < 0) return `Was due ${dateLabel(task.due_at)}`
  const hours = Math.round(diff / 3600000)
  if (hours < 24) return `Due in ${Math.max(1, hours)} hour${hours === 1 ? '' : 's'} · ${dateLabel(task.due_at)}`
  return `Due ${dateLabel(task.due_at)}`
}

export function SubmittedFiles({ files, removing, onToggleRemove }) {
  if (!files?.length) return null
  return (
    <ul className="course-file-grid">
      {files.map((file) => {
        const marked = removing?.includes(file.id)
        return (
          <li key={file.id} className={marked ? 'is-removed' : ''}>
            {file.kind === 'image'
              ? <a href={file.preview_url} target="_blank" rel="noreferrer noopener"><img src={file.preview_url} alt={file.name} loading="lazy" /></a>
              : <video src={file.preview_url} controls preload="metadata" />}
            <div>
              <a href={file.download_url} title={file.name}>{file.kind === 'image' ? <ImageGlyph size={13} /> : <FileVideo size={13} />} {file.name}</a>
              <small>{fileSize(file.size)}</small>
            </div>
            {onToggleRemove && (
              <button type="button" className="portal-small-button" onClick={() => onToggleRemove(file.id)}>{marked ? 'Keep' : 'Remove'}</button>
            )}
          </li>
        )
      })}
    </ul>
  )
}

/* ------------------------------------------------------------------ student */

function SubmissionForm({ task, notify, onSubmitted }) {
  const submission = task.submission
  const [files, setFiles] = useState([])
  const [removing, setRemoving] = useState([])
  const [link, setLink] = useState(submission?.link || '')
  const [notes, setNotes] = useState(submission?.notes || '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const previews = useMemo(() => files.map((file) => ({ file, url: URL.createObjectURL(file) })), [files])
  useEffect(() => () => previews.forEach((item) => URL.revokeObjectURL(item.url)), [previews])

  const accept = [...(task.accepts_images ? IMAGE_EXTENSIONS : []), ...(task.accepts_videos ? VIDEO_EXTENSIONS : [])]
  const keptCount = (submission?.files || []).filter((file) => !removing.includes(file.id)).length
  const slotsLeft = task.max_files - keptCount - files.length

  const addFiles = (event) => {
    const chosen = Array.from(event.target.files || [])
    event.target.value = ''
    setError('')
    const valid = []
    for (const file of chosen) {
      const extension = extensionOf(file.name)
      const isImage = IMAGE_EXTENSIONS.includes(extension)
      if (!accept.includes(extension)) { setError(`${file.name} is not accepted. Allowed: ${accept.join(', ')}.`); continue }
      if (file.size > (isImage ? IMAGE_LIMIT : VIDEO_LIMIT)) { setError(`${file.name} is too large. Screenshots can be up to 10 MB and videos up to 50 MB.`); continue }
      valid.push(file)
    }
    if (valid.length > slotsLeft) setError(`You can attach ${task.max_files} file${task.max_files === 1 ? '' : 's'} in total.`)
    setFiles((current) => [...current, ...valid.slice(0, Math.max(0, slotsLeft))])
  }

  const submit = async (event) => {
    event.preventDefault()
    setError('')
    const trimmedLink = link.trim()
    if (trimmedLink && !/^https?:\/\/\S+$/i.test(trimmedLink)) { setError('Enter a full link starting with http:// or https://.'); return }
    if (!trimmedLink && keptCount === 0 && files.length === 0) { setError('Add a screenshot, a video, or a link before submitting.'); return }
    const form = new FormData()
    files.forEach((file) => form.append('files', file))
    removing.forEach((id) => form.append('remove_file_ids', String(id)))
    form.append('link', trimmedLink)
    form.append('notes', notes.trim())
    setBusy(true)
    notify.clear()
    try {
      await portalApi(`/api/course-tasks/${task.id}/submission/`, { method: 'POST', body: form })
      setFiles([]); setRemoving([])
      onSubmitted(submission ? 'Submission updated.' : 'Task submitted. Your instructor will review it.')
    } catch (submitError) {
      setError(submitError.message || 'Your submission could not be uploaded.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="course-submission-form" onSubmit={submit}>
      {submission?.files?.length > 0 && (
        <div>
          <span className="course-form-label">Submitted files</span>
          <SubmittedFiles files={submission.files} removing={removing} onToggleRemove={(id) => setRemoving((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]))} />
        </div>
      )}
      {accept.length > 0 && (
        <div className="course-upload-zone">
          <label className={`portal-secondary-button course-file-button${slotsLeft <= 0 ? ' is-disabled' : ''}`}>
            <Upload size={15} /> {task.accepts_images && task.accepts_videos ? 'Add screenshots or videos' : task.accepts_images ? 'Add screenshots' : 'Add videos'}
            <input type="file" multiple accept={accept.join(',')} disabled={slotsLeft <= 0} onChange={addFiles} />
          </label>
          <small className="course-field-hint">{accept.join(', ')} · screenshots up to 10 MB, videos up to 50 MB · {Math.max(0, slotsLeft)} of {task.max_files} file slot{task.max_files === 1 ? '' : 's'} left</small>
          {previews.length > 0 && (
            <ul className="course-file-grid">
              {previews.map(({ file, url }, index) => (
                <li key={url}>
                  {file.type.startsWith('video/') ? <video src={url} controls preload="metadata" /> : <img src={url} alt={file.name} />}
                  <div><span title={file.name}>{file.name}</span><small>{fileSize(file.size)} · new</small></div>
                  <button type="button" className="portal-small-button" onClick={() => setFiles((current) => current.filter((_, i) => i !== index))}>Remove</button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {task.accepts_links && (
        <label>Link <span className="course-field-hint">e.g. GitHub, Drive or a deployed demo</span>
          <input type="url" maxLength={500} value={link} onChange={(event) => setLink(event.target.value)} placeholder="https://" />
        </label>
      )}
      <label>Notes for your instructor <span className="course-field-hint">Optional</span>
        <textarea rows={2} maxLength={3000} value={notes} onChange={(event) => setNotes(event.target.value)} />
      </label>
      {error && <p className="portal-error" role="alert">{error}</p>}
      <div className="course-inline-actions">
        <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Uploading…' : submission ? 'Update submission' : 'Submit task'}</button>
      </div>
    </form>
  )
}

export function StudentTaskCard({ task, notify, open, onToggle, onSubmitted, moduleLabel }) {
  const submission = task.submission
  const now = Date.now()
  const canSubmit = task.state !== 'approved' && task.state !== 'closed'
    && (now <= new Date(task.due_at).getTime() || task.allow_late || task.state === 'needs_changes')
  return (
    <article className={`course-task-card${open ? ' is-open' : ''}`}>
      <button type="button" className="course-task-summary" onClick={onToggle} aria-expanded={open}>
        <div>
          <div className="course-tag-row">
            {task.week_number && <span className="course-tag tone-navy">Week {task.week_number}</span>}
            {moduleLabel && <span className="course-tag tone-navy">{moduleLabel}</span>}
            <StatusBadge className="course-tag" status={task.state} label={TASK_STATES[task.state]} />
            {submission?.is_late && <StatusBadge className="course-tag" status="late" />}
            {!task.is_required && <span className="course-tag tone-navy">Optional</span>}
          </div>
          <h4>{task.title}</h4>
          <small>{dueLabel(task)} · {acceptedLabel(task)} · {task.max_score} marks</small>
        </div>
        {submission?.status === 'approved' && <strong className="course-task-score">{submission.score} / {task.max_score}</strong>}
        {open ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
      </button>
      {open && (
        <div className="course-task-body">
          <div className="course-prose"><Linkified text={task.instructions} /></div>
          {submission?.evaluated_at && (
            <div className={`course-review-note ${submission.status === 'approved' ? 'is-approved' : 'is-changes'}`}>
              <strong>{submission.status === 'approved' ? `Approved · ${submission.score} / ${task.max_score}` : 'Changes requested'}</strong>
              {submission.feedback && <p><Linkified text={submission.feedback} /></p>}
              <small>{submission.evaluated_by_name ? `${submission.evaluated_by_name} · ` : ''}{dateLabel(submission.evaluated_at)}</small>
            </div>
          )}
          {submission && (
            <p className="course-submission-receipt">
              <CircleCheck size={14} aria-hidden="true" /> Submitted {dateLabel(submission.submitted_at)}{submission.is_late ? ' (after the deadline)' : ''}
              {submission.status === 'submitted' && ' · waiting for your Lead to review'}
            </p>
          )}
          {canSubmit ? (
            <SubmissionForm key={submission?.submitted_at || 'new'} task={task} notify={notify} onSubmitted={onSubmitted} />
          ) : (
            <>
              {submission?.link && <a className="course-link-out" href={submission.link} target="_blank" rel="noreferrer noopener"><Link2 size={14} /> {submission.link}</a>}
              <SubmittedFiles files={submission?.files} />
              {submission?.notes && <p className="course-muted">Your notes: {submission.notes}</p>}
              {!submission && <p className="course-muted">The deadline has passed and this task no longer accepts submissions.</p>}
              {submission && task.state !== 'approved' && <p className="course-muted">The deadline has passed, so this submission can no longer be changed.</p>}
            </>
          )}
        </div>
      )}
    </article>
  )
}

function StudentTasks({ course, notify, onOpenModule }) {
  const tasks = useCourseData(`/api/courses/${course.id}/tasks/`)
  const modules = useCourseData(`/api/courses/${course.id}/modules/`)
  const [openId, setOpenId] = useState(null)
  const moduleList = modules.data || []
  if (tasks.loading) return <div className="portal-loading-inline">Loading tasks…</div>
  if (tasks.error) return <EmptyPanel title="Tasks unavailable" detail={tasks.error} />
  const list = tasks.data || []
  const pending = list.filter((task) => ['open', 'needs_changes', 'late_allowed'].includes(task.state)).length
  return (
    <section className="course-section">
      <div className="course-section-heading">
        <div><span className="portal-kicker">WEEKLY TASKS</span><h3>Submit your work</h3><p>{list.length ? `${pending} task${pending === 1 ? '' : 's'} waiting for you · upload screenshots, screen recordings or a link.` : 'Upload screenshots, screen recordings or a link for each task.'}</p></div>
        {moduleList.length > 0 && onOpenModule && (
          <label className="module-picker">
            <span>Show one module</span>
            <select value="" onChange={(event) => event.target.value && onOpenModule(Number(event.target.value))}>
              <option value="">All modules</option>
              {moduleList.map((module, index) => <option key={module.id} value={module.id}>Module {index + 1} · {module.title}</option>)}
            </select>
          </label>
        )}
      </div>
      {list.length === 0 ? <EmptyPanel icon={ListChecks} title="No tasks yet" detail="Weekly tasks from your instructor will appear here." /> : (
        <div className="course-list">
          {list.map((task) => (
            <StudentTaskCard
              key={task.id}
              task={task}
              notify={notify}
              moduleLabel={moduleName(moduleList, task.module)}
              open={openId === task.id}
              onToggle={() => setOpenId(openId === task.id ? null : task.id)}
              onSubmitted={(message) => { notify.success(message); tasks.reload({ quiet: true }) }}
            />
          ))}
        </div>
      )}
    </section>
  )
}

/* ------------------------------------------------------------------ lead */

function TaskForm({ course, initial, modules, onCancel, onSaved }) {
  const [values, setValues] = useState(() => ({
    title: initial?.title || '',
    instructions: initial?.instructions || '',
    week_number: initial?.week_number ?? '',
    due_at: toLocalInput(initial?.due_at),
    max_score: initial?.max_score ?? 10,
    accepts_images: initial?.accepts_images ?? true,
    accepts_videos: initial?.accepts_videos ?? true,
    accepts_links: initial?.accepts_links ?? true,
    max_files: initial?.max_files ?? 3,
    allow_late: initial?.allow_late ?? false,
    module: initial?.module ?? '',
    is_required: initial?.is_required ?? true,
  }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const update = (key, value) => setValues((current) => ({ ...current, [key]: value }))

  const save = async (publish) => {
    setError('')
    if (!values.title.trim()) { setError('Enter a task title.'); return }
    if (!values.instructions.trim()) { setError('Add instructions so students know what to submit.'); return }
    if (!values.due_at) { setError('Choose a due date and time.'); return }
    if (!values.accepts_images && !values.accepts_videos && !values.accepts_links) { setError('Accept at least one submission type.'); return }
    const payload = {
      ...values,
      title: values.title.trim(),
      instructions: values.instructions.trim(),
      week_number: values.week_number === '' ? null : Number(values.week_number),
      due_at: fromLocalInput(values.due_at),
      max_score: Number(values.max_score),
      max_files: Number(values.max_files),
      module: values.module === '' ? null : Number(values.module),
      is_published: publish,
    }
    setBusy(true)
    try {
      const saved = await portalApi(initial ? `/api/course-tasks/${initial.id}/` : `/api/courses/${course.id}/tasks/`, {
        method: initial ? 'PATCH' : 'POST', ...jsonBody(payload),
      })
      onSaved(saved, publish ? 'Task saved and published.' : 'Task saved as a draft.')
    } catch (saveError) {
      setError(saveError.message || 'The task could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="course-section" onSubmit={(event) => { event.preventDefault(); save(initial?.is_published ?? false) }}>
      <div className="course-section-heading">
        <div><span className="portal-kicker">{initial ? 'EDIT TASK' : 'CREATE TASK'}</span><h3>{initial ? initial.title : 'New weekly task'}</h3><p>Students submit screenshots, screen-recorded videos or a link. You review and score each submission.</p></div>
        <button type="button" className="portal-icon-button" onClick={onCancel} aria-label="Close task form"><X size={18} /></button>
      </div>
      <div className="course-form-grid course-form-grid-3">
        <label className="course-form-wide">Task title<input required maxLength={180} value={values.title} onChange={(event) => update('title', event.target.value)} placeholder="e.g. Build a responsive landing page" /></label>
        <label className="course-form-wide">Module <span className="course-field-hint">Required tasks count towards this module&apos;s completion</span>
          <select value={values.module} onChange={(event) => update('module', event.target.value)}>
            <option value="">Course-wide (not part of a module)</option>
            {(modules || []).map((module, index) => <option key={module.id} value={module.id}>Module {index + 1} · {module.title}</option>)}
          </select>
        </label>
        <label>Week <span className="course-field-hint">Optional</span><input type="number" min={1} max={52} value={values.week_number} onChange={(event) => update('week_number', event.target.value)} /></label>
        <label>Due at<input type="datetime-local" required value={values.due_at} onChange={(event) => update('due_at', event.target.value)} /></label>
        <label>Maximum score<input type="number" min={1} max={1000} required value={values.max_score} onChange={(event) => update('max_score', event.target.value)} /></label>
        <label className="course-form-wide">Instructions<textarea required rows={4} value={values.instructions} onChange={(event) => update('instructions', event.target.value)} placeholder="What to build, what to capture in screenshots or video, and how it will be scored." /></label>
      </div>
      <fieldset className="course-check-group">
        <legend>Students can submit</legend>
        <label className="course-check"><input type="checkbox" checked={values.accepts_images} onChange={(event) => update('accepts_images', event.target.checked)} /> Screenshots <small>PNG, JPG, WebP · 10 MB</small></label>
        <label className="course-check"><input type="checkbox" checked={values.accepts_videos} onChange={(event) => update('accepts_videos', event.target.checked)} /> Videos <small>MP4, MOV, WebM · 50 MB</small></label>
        <label className="course-check"><input type="checkbox" checked={values.accepts_links} onChange={(event) => update('accepts_links', event.target.checked)} /> A link <small>GitHub, Drive, demo</small></label>
        {(values.accepts_images || values.accepts_videos) && (
          <label className="course-inline-number">Files per student<input type="number" min={1} max={10} value={values.max_files} onChange={(event) => update('max_files', event.target.value)} /></label>
        )}
        <label className="course-check"><input type="checkbox" checked={values.allow_late} onChange={(event) => update('allow_late', event.target.checked)} /> Accept late submissions <small>marked as late</small></label>
        <label className="course-check"><input type="checkbox" checked={values.is_required} disabled={values.module === ''} onChange={(event) => update('is_required', event.target.checked)} /> Required to complete the module <small>{values.module === '' ? 'choose a module first' : 'optional tasks do not block completion'}</small></label>
      </fieldset>
      {error && <p className="portal-error" role="alert">{error}</p>}
      <div className="portal-editor-actions">
        <button type="button" className="portal-secondary-button" onClick={onCancel}>Cancel</button>
        {initial?.is_published
          ? <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Saving…' : 'Save task'}</button>
          : <>
            <button type="submit" className="portal-secondary-button" disabled={busy}>{busy ? 'Saving…' : 'Save draft'}</button>
            <button type="button" className="portal-primary-button" disabled={busy} onClick={() => save(true)}>Save &amp; publish</button>
          </>}
      </div>
    </form>
  )
}

export function ReviewCard({ submission, task, notify, onReviewed }) {
  const [score, setScore] = useState(submission.score ?? '')
  const [feedback, setFeedback] = useState(submission.feedback || '')
  const [busy, run] = useCourseAction(notify)
  const review = async (status) => {
    if (status === 'approved' && score === '') { notify.error(`Enter a score out of ${task.max_score} to approve ${submission.student.full_name}'s work.`); return }
    if (status === 'needs_changes' && !feedback.trim() && !window.confirm('Request changes without writing feedback?')) return
    const result = await run(() => portalApi(`/api/course-task-submissions/${submission.id}/review/`, {
      method: 'PATCH',
      ...jsonBody({ status, score: score === '' ? null : Number(score), feedback: feedback.trim() }),
    }), status === 'approved' ? `Approved ${submission.student.full_name}'s submission.` : `Changes requested from ${submission.student.full_name}.`)
    if (result.ok) onReviewed(result.result)
  }
  return (
    <article className="course-review-card">
      <header>
        <div>
          <strong>{submission.student.full_name}</strong>
          <small>{[submission.student.roll_number, submission.student.branch, submission.student.year_of_study && `Year ${submission.student.year_of_study}`].filter(Boolean).join(' · ')}</small>
        </div>
        <div className="course-tag-row">
          {submission.is_late && <StatusBadge className="course-tag" status="late" />}
          <StatusBadge className="course-tag" status={submission.status} label={TASK_STATES[submission.status]} />
        </div>
      </header>
      <small className="course-muted">Submitted {dateLabel(submission.submitted_at)}</small>
      {submission.link && <a className="course-link-out" href={submission.link} target="_blank" rel="noreferrer noopener"><ExternalLink size={14} /> {submission.link}</a>}
      <SubmittedFiles files={submission.files} />
      {submission.notes && <p className="course-submission-notes"><Paperclip size={13} /> {submission.notes}</p>}
      <div className="course-review-form">
        <label>Score<span className="course-score-input"><input type="number" min={0} max={task.max_score} value={score} onChange={(event) => setScore(event.target.value)} /> / {task.max_score}</span></label>
        <label>Feedback<textarea rows={2} maxLength={5000} value={feedback} onChange={(event) => setFeedback(event.target.value)} placeholder="What worked, and what to improve" /></label>
        <div className="course-inline-actions">
          <button type="button" className="portal-secondary-button" disabled={busy} onClick={() => review('needs_changes')}>Request changes</button>
          <button type="button" className="portal-primary-button" disabled={busy} onClick={() => review('approved')}>{submission.status === 'approved' ? 'Update approval' : 'Approve'}</button>
        </div>
      </div>
    </article>
  )
}

function TaskSubmissions({ taskId, notify, onBack }) {
  const data = useCourseData(`/api/course-tasks/${taskId}/submissions/`)
  const [filter, setFilter] = useState('submitted')
  if (data.loading) return <div className="portal-loading-inline">Loading submissions…</div>
  if (data.error) return <EmptyPanel title="Submissions unavailable" detail={data.error} />
  const { task, submissions, missing } = data.data
  const counts = {
    submitted: submissions.filter((item) => item.status === 'submitted').length,
    needs_changes: submissions.filter((item) => item.status === 'needs_changes').length,
    approved: submissions.filter((item) => item.status === 'approved').length,
    missing: missing.length,
  }
  const filters = [['submitted', 'To review'], ['needs_changes', 'Changes requested'], ['approved', 'Approved'], ['missing', 'Not submitted']]
  const shown = submissions.filter((item) => item.status === filter)
  const replace = (updated) => data.setData({ ...data.data, submissions: submissions.map((item) => (item.id === updated.id ? updated : item)) })
  return (
    <section className="course-section">
      <div className="course-section-heading">
        <div><span className="portal-kicker">CREATE &amp; EVALUATE TASKS</span><h3>{task.title}</h3><p>{dueLabel(task)} · {task.max_score} marks · {acceptedLabel(task)}</p></div>
        <button type="button" className="portal-secondary-button" onClick={onBack}><ArrowLeft size={15} /> All tasks</button>
      </div>
      <div className="hackathon-workspace-tabs course-subtabs" role="tablist">
        {filters.map(([key, label]) => (
          <button type="button" role="tab" aria-selected={filter === key} key={key} className={filter === key ? 'active' : ''} onClick={() => setFilter(key)}>{label} <span>{counts[key]}</span></button>
        ))}
      </div>
      {filter === 'missing' ? (
        missing.length === 0 ? <EmptyPanel title="Everyone has submitted" detail="All eligible students have submitted this task." /> : (
          <ul className="course-people-list">
            {missing.map((student) => <li key={student.id}><strong>{student.full_name}</strong><small>{[student.roll_number || student.username, student.branch, student.year_of_study && `Year ${student.year_of_study}`].filter(Boolean).join(' · ')}</small></li>)}
          </ul>
        )
      ) : shown.length === 0 ? (
        <EmptyPanel title="Nothing here" detail={filter === 'submitted' ? 'New submissions waiting for review will appear here.' : 'Submissions with this status will appear here.'} />
      ) : (
        <div className="course-review-grid">
          {shown.map((submission) => <ReviewCard key={`${submission.id}-${submission.evaluated_at || submission.submitted_at}`} submission={submission} task={task} notify={notify} onReviewed={replace} />)}
        </div>
      )}
    </section>
  )
}

function LeadTasks({ course, notify, onCourseChanged }) {
  const tasks = useCourseData(`/api/courses/${course.id}/tasks/`)
  const modules = useCourseData(`/api/courses/${course.id}/modules/`)
  const moduleList = modules.data || []
  const [busy, run] = useCourseAction(notify)
  const [editing, setEditing] = useState(null)
  const [reviewing, setReviewing] = useState(null)

  if (reviewing) return <TaskSubmissions taskId={reviewing} notify={notify} onBack={() => { setReviewing(null); tasks.reload({ quiet: true }) }} />
  if (editing) {
    return <TaskForm course={course} initial={editing === 'new' ? null : editing} modules={moduleList} onCancel={() => setEditing(null)} onSaved={(_, message) => { setEditing(null); notify.success(message); tasks.reload({ quiet: true }); onCourseChanged?.() }} />
  }
  if (tasks.loading) return <div className="portal-loading-inline">Loading tasks…</div>
  if (tasks.error) return <EmptyPanel title="Tasks unavailable" detail={tasks.error} />

  const togglePublish = async (task) => {
    const result = await run(() => portalApi(`/api/course-tasks/${task.id}/`, { method: 'PATCH', ...jsonBody({ is_published: !task.is_published }) }), task.is_published ? 'Task moved back to drafts.' : 'Task published.')
    if (result.ok) tasks.reload({ quiet: true })
  }
  const remove = async (task) => {
    const warning = task.submission_count ? ` ${task.submission_count} submission${task.submission_count === 1 ? '' : 's'} and their files will also be deleted.` : ''
    if (!window.confirm(`Delete "${task.title}"?${warning}`)) return
    const result = await run(() => portalApi(`/api/course-tasks/${task.id}/`, { method: 'DELETE' }), 'Task deleted.')
    if (result.ok) { tasks.reload({ quiet: true }); onCourseChanged?.() }
  }

  const list = tasks.data || []
  return (
    <section className="course-section">
      <div className="course-section-heading">
        <div><span className="portal-kicker">CREATE &amp; EVALUATE TASKS</span><h3>Weekly tasks</h3><p>Assign work, collect screenshots and videos, then approve or request changes.</p></div>
        <button type="button" className="portal-primary-button" onClick={() => setEditing('new')}><Plus size={16} /> New task</button>
      </div>
      {list.length === 0 ? <EmptyPanel icon={ListChecks} title="No tasks yet" detail="Create a weekly task and publish it for your students." /> : (
        <div className="course-list">
          {list.map((task) => (
            <article className="course-list-row" key={task.id}>
              <div className="course-list-main">
                <div className="course-tag-row">
                  {task.week_number && <span className="course-tag tone-navy">Week {task.week_number}</span>}
                  {task.module && <span className="course-tag tone-navy">{moduleName(moduleList, task.module)}</span>}
                  {task.module && !task.is_required && <span className="course-tag tone-navy">Optional</span>}
                  <StatusBadge className="course-tag" status={task.is_published ? 'published' : 'draft'} />
                  {task.pending_count > 0 && <StatusBadge className="course-tag" status="to_review" label={`${task.pending_count} to review`} />}
                </div>
                <h4>{task.title}</h4>
                <small>{dueLabel(task)} · {acceptedLabel(task)} · {task.max_score} marks{task.allow_late ? ' · late allowed' : ''}</small>
              </div>
              <div className="course-list-stats">
                <span><strong>{task.submission_count}</strong> submitted</span>
                <span><strong>{task.approved_count}</strong> approved</span>
              </div>
              <div className="course-row-actions">
                <button type="button" className="portal-small-button" onClick={() => setReviewing(task.id)}>Review</button>
                <button type="button" className="portal-small-button" onClick={() => setEditing(task)}><Pencil size={14} /> Edit</button>
                <button type="button" className="portal-small-button" disabled={busy} onClick={() => togglePublish(task)}>{task.is_published ? 'Unpublish' : 'Publish'}</button>
                <button type="button" className="portal-small-button portal-danger-button" disabled={busy} onClick={() => remove(task)} aria-label={`Delete ${task.title}`}><Trash2 size={14} /></button>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  )
}

export default function CourseTasks({ course, isLead, notify, onCourseChanged, onOpenModule }) {
  return isLead
    ? <LeadTasks course={course} notify={notify} onCourseChanged={onCourseChanged} />
    : <StudentTasks course={course} notify={notify} onOpenModule={onOpenModule} />
}
