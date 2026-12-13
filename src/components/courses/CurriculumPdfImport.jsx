import { useState } from 'react'
import { CheckCircle2, FileText, Sparkles, Upload, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { dayLabel } from './courseUtils.jsx'

export const CURRICULUM_PDF_LIMIT = 15 * 1024 * 1024
const ATTACHED = 'the curriculum PDF'

function plural(count, word) {
  return `${count} ${word}${count === 1 ? '' : 's'}`
}

export function joinList(items) {
  if (items.length <= 1) return items.join('')
  return `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`
}

/** Adds days to a YYYY-MM-DD date without time-zone drift. */
export function addDays(isoDate, days) {
  const [year, month, day] = String(isoDate).split('-').map(Number)
  const date = new Date(Date.UTC(year, month - 1, day + days))
  return date.toISOString().slice(0, 10)
}

/** Default switches. Courses that already have modules or tasks start unticked to avoid duplicates. */
export function choicesFor(result, existing = {}) {
  return {
    modules: result.modules.length > 0 && !existing.modules,
    tasks: result.tasks.length > 0 && !existing.tasks,
    attach: true,
  }
}

/** Upload box: checks the PDF, has the server read it and hands back its suggestions. */
export function CurriculumPdfPicker({ onRead, disabled = false }) {
  const [state, setState] = useState({ status: 'idle', message: '', name: '' })

  const choose = async (event) => {
    const file = event.target.files?.[0] || null
    event.target.value = ''
    if (!file) return
    if (!/\.pdf$/i.test(file.name)) { setState({ status: 'error', message: 'Choose a PDF file (.pdf).', name: file.name }); return }
    if (file.size > CURRICULUM_PDF_LIMIT) { setState({ status: 'error', message: 'Curriculum PDFs must be 15 MB or smaller.', name: file.name }); return }
    setState({ status: 'reading', message: '', name: file.name })
    try {
      const body = new FormData()
      body.append('file', file)
      const result = await portalApi('/api/courses/curriculum/extract/', { method: 'POST', body })
      setState({ status: 'done', message: '', name: file.name })
      onRead(result, file)
    } catch (readError) {
      setState({ status: 'error', message: readError.message || 'The PDF could not be read.', name: file.name })
    }
  }

  const reading = state.status === 'reading'
  return (
    <div className="course-pdf-picker">
      <span className="course-pdf-icon" aria-hidden="true"><Sparkles size={20} /></span>
      <div className="course-pdf-copy">
        <strong>Auto-fill from a curriculum PDF</strong>
        <small>Upload the course curriculum to fill in the course details, weekly modules and tasks. You can review and change everything before saving.</small>
        <small className="course-field-hint">Text-based PDFs (exported from Word, Google Docs or Canva) · up to 15 MB</small>
        {reading && <small className="course-pdf-status" role="status">Reading {state.name}…</small>}
        {state.status === 'error' && <p className="portal-error" role="alert">{state.message}</p>}
      </div>
      <label className={`portal-secondary-button course-file-button${disabled || reading ? ' is-disabled' : ''}`}>
        <Upload size={15} /> {reading ? 'Reading PDF…' : state.status === 'done' ? 'Use another PDF' : 'Upload curriculum PDF'}
        <input type="file" accept=".pdf,application/pdf" onChange={choose} disabled={disabled || reading} aria-label="Upload curriculum PDF" />
      </label>
    </div>
  )
}

/** What the PDF produced, with switches for what to add to the course. */
export function CurriculumImportPreview({ result, file, choices, onChange, startsOn, onDiscard, detailsApplied = false, existing = {} }) {
  const modules = result.modules || []
  const tasks = result.tasks || []
  const unit = (result.unit_label || 'module').toLowerCase()
  const toggle = (key) => onChange({ ...choices, [key]: !choices[key] })

  return (
    <section className="course-pdf-preview" aria-label="Curriculum found in the PDF">
      <header>
        <span className="course-pdf-found" aria-hidden="true"><CheckCircle2 size={18} /></span>
        <div>
          <strong>Read {result.file_name || file?.name || 'the PDF'} · {plural(result.pages || 0, 'page')}</strong>
          <small>
            Found {plural(modules.length, unit)} and {plural(tasks.length, 'weekly task')}
            {detailsApplied ? '. The course name and descriptions below were filled from the PDF.' : '.'}
          </small>
        </div>
        {onDiscard && <button type="button" className="portal-icon-button" onClick={onDiscard} aria-label="Discard the PDF suggestions"><X size={16} /></button>}
      </header>

      {(result.warnings || []).map((warning) => <p key={warning} className="course-pdf-warning">{warning}</p>)}
      {(existing.modules > 0 || existing.tasks > 0) && (
        <p className="course-pdf-warning">
          This course already has {joinList([existing.modules > 0 && plural(existing.modules, 'module'), existing.tasks > 0 && plural(existing.tasks, 'task')].filter(Boolean))}.
          Anything you tick is added after them, so leave a box unticked if it is already in the course.
        </p>
      )}

      <div className="course-pdf-options">
        {modules.length > 0 && (
          <label className="course-check">
            <input type="checkbox" checked={choices.modules} onChange={() => toggle('modules')} />
            <span>Add {plural(modules.length, 'curriculum module')} <small>one per {unit}, with its topics</small></span>
          </label>
        )}
        {tasks.length > 0 && (
          <label className="course-check">
            <input type="checkbox" checked={choices.tasks} onChange={() => toggle('tasks')} />
            <span>Add {plural(tasks.length, 'weekly task')} as drafts <small>due at the end of each week from {startsOn ? dayLabel(startsOn) : 'the day you save'} · publish them after checking the dates</small></span>
          </label>
        )}
        <label className="course-check">
          <input type="checkbox" checked={choices.attach} onChange={() => toggle('attach')} />
          <span>Attach the PDF to course materials <small>students can download the full curriculum</small></span>
        </label>
      </div>

      {modules.length > 0 && (
        <details className="course-pdf-details">
          <summary>Show what was found</summary>
          <ol className="course-pdf-units">
            {modules.map((module) => (
              <li key={`${module.label}-${module.number}`}>
                <span className="course-pdf-unit-number">{module.label} {module.number}</span>
                <div>
                  <strong>{module.title}</strong>
                  {module.topics.length > 0 && <small>{module.topics.join(' · ')}</small>}
                  {tasks.filter((task) => task.number === module.number).map((task) => (
                    <small key={task.title} className="course-pdf-task"><FileText size={13} aria-hidden="true" /> {task.instructions}</small>
                  ))}
                </div>
              </li>
            ))}
          </ol>
        </details>
      )}
    </section>
  )
}

/**
 * Saves the accepted modules, draft tasks and (optionally) the PDF itself to a course.
 * Returns the parts that were added and, if attaching the PDF failed, why.
 */
export async function importCurriculum(courseId, result, file, choices) {
  const added = []
  const payload = {
    modules: choices.modules ? result.modules.map(({ title, summary, topics }) => ({ title, summary, topics })) : [],
    tasks: choices.tasks
      ? result.tasks.map(({ number, week_number: weekNumber, title, instructions }) => ({ number, week_number: weekNumber, title, instructions }))
      : [],
  }
  if (payload.modules.length || payload.tasks.length) {
    const done = await portalApi(`/api/courses/${courseId}/curriculum/import/`, { method: 'POST', body: JSON.stringify(payload) })
    if (done.modules_created) added.push(plural(done.modules_created, 'module'))
    if (done.tasks_created) added.push(plural(done.tasks_created, 'draft weekly task'))
  }
  if (choices.attach && file) {
    try {
      const body = new FormData()
      body.append('file', file)
      body.append('title', 'Course curriculum (PDF)')
      body.append('description', 'The full curriculum for this course.')
      await portalApi(`/api/courses/${courseId}/materials/`, { method: 'POST', body })
      added.push(ATTACHED)
    } catch (attachError) {
      return { added, error: `The PDF itself could not be attached: ${attachError.message}` }
    }
  }
  return { added, error: '' }
}

export function importMessage({ added, error }, choices) {
  const parts = []
  const attached = added.includes(ATTACHED)
  const items = added.filter((item) => item !== ATTACHED)
  if (items.length) parts.push(`Added ${joinList(items)} from the curriculum PDF${attached ? ', and attached the PDF to course materials' : ''}.`)
  else if (attached) parts.push('Attached the curriculum PDF to course materials.')
  if (choices.tasks && items.some((item) => item.includes('task'))) parts.push('Check the task due dates in the Tasks tab, then publish them.')
  if (error) parts.push(error)
  return parts.join(' ')
}
