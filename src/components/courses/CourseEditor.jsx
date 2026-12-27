import { useEffect, useMemo, useState } from 'react'
import { ImagePlus, X } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { yearLabel } from './courseUtils.jsx'
import {
  CurriculumImportPreview,
  CurriculumPdfPicker,
  addDays,
  choicesFor,
  importCurriculum,
  importMessage,
} from './CurriculumPdfImport.jsx'
import '../../courses.css'

const BANNER_TYPES = ['image/png', 'image/jpeg', 'image/webp']

function ChoiceChips({ legend, hint, allLabel, options, selected, onChange, format = (value) => value }) {
  const toggle = (value) => onChange(
    selected.includes(value) ? selected.filter((item) => item !== value) : [...selected, value],
  )
  return (
    <fieldset className="course-choice-group portal-editor-wide">
      <legend>{legend}</legend>
      {hint && <p>{hint}</p>}
      <div className="course-choice-chips">
        <button type="button" className={selected.length === 0 ? 'selected' : ''} aria-pressed={selected.length === 0} onClick={() => onChange([])}>
          {allLabel}
        </button>
        {options.map((option) => (
          <button type="button" key={option} className={selected.includes(option) ? 'selected' : ''} aria-pressed={selected.includes(option)} onClick={() => toggle(option)}>
            {format(option)}
          </button>
        ))}
      </div>
    </fieldset>
  )
}

/** Create or edit a course: details, instructor, branch & year eligibility, dates and banner. */
export default function CourseEditor({ item, user, onCancel, onSaved }) {
  const [options, setOptions] = useState({ branches: [], years: [], instructors: [] })
  const [values, setValues] = useState(() => ({
    title: item?.title || '',
    short_description: item?.short_description || '',
    description: item?.description || '',
    instructor: item ? (item.instructor ?? '') : (user?.id ?? ''),
    starts_on: item?.starts_on || '',
    ends_on: item?.ends_on || '',
    eligible_branches: item?.eligible_branches || [],
    eligible_years: item?.eligible_years || [],
    resources: (item?.resources || []).join('\n'),
    is_published: item?.is_published || false,
  }))
  const [banner, setBanner] = useState(null)
  const [removeBanner, setRemoveBanner] = useState(false)
  const [busy, setBusy] = useState(false)
  const [formError, setFormError] = useState('')
  const [dirty, setDirty] = useState(false)
  // Suggestions read from an uploaded curriculum PDF, and which of them to add on save.
  const [pdf, setPdf] = useState(null)
  const [pdfChoices, setPdfChoices] = useState(null)
  const [autoEndsOn, setAutoEndsOn] = useState('')
  const bannerPreview = useMemo(() => (banner ? URL.createObjectURL(banner) : ''), [banner])

  useEffect(() => () => { if (bannerPreview) URL.revokeObjectURL(bannerPreview) }, [bannerPreview])

  useEffect(() => {
    let active = true
    Promise.all([portalApi('/api/courses/access/'), portalApi('/api/courses/instructors/')])
      .then(([access, instructors]) => {
        if (active) setOptions({ branches: access.branches, years: access.years, instructors })
      })
      .catch((loadError) => active && setFormError(loadError.message || 'Course options could not be loaded.'))
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (!dirty) return undefined
    const warn = (event) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const update = (key, value) => { setDirty(true); setValues((current) => ({ ...current, [key]: value })) }
  const cancel = () => { if (!dirty || window.confirm('Discard your unsaved course changes?')) onCancel() }

  const durationWeeks = pdf?.result.course.duration_weeks || 0
  const suggestedEnd = (startsOn) => (startsOn && durationWeeks ? addDays(startsOn, durationWeeks * 7 - 1) : '')

  const changeStart = (startsOn) => {
    // Keep a PDF-suggested end date in step with the start date until the Lead edits it.
    const keepAuto = durationWeeks && (!values.ends_on || values.ends_on === autoEndsOn)
    const nextEnd = keepAuto ? suggestedEnd(startsOn) : values.ends_on
    setDirty(true)
    setValues((current) => ({ ...current, starts_on: startsOn, ends_on: nextEnd }))
    if (keepAuto) setAutoEndsOn(nextEnd)
  }

  const applyPdf = (result, file) => {
    const found = result.course
    const typed = [values.title, values.short_description, values.description].some((value) => value.trim())
    const replace = !typed || window.confirm(item
      ? 'Replace this course’s name and descriptions with the ones from the PDF?'
      : 'Replace the course name and descriptions you typed with the ones from the PDF?')
    const weeks = found.duration_weeks || 0
    const end = weeks && values.starts_on && !values.ends_on ? addDays(values.starts_on, weeks * 7 - 1) : ''
    setValues((current) => ({
      ...current,
      ...(replace ? {
        title: found.title || current.title,
        short_description: found.short_description || current.short_description,
        description: found.description || current.description,
      } : {}),
      ...(end ? { ends_on: end } : {}),
    }))
    if (end) setAutoEndsOn(end)
    setPdf({ result, file, detailsApplied: replace })
    setPdfChoices(choicesFor(result, item?.stats))
    setFormError('')
    setDirty(true)
  }

  const discardPdf = () => { setPdf(null); setPdfChoices(null) }

  const chooseBanner = (event) => {
    const file = event.target.files?.[0] || null
    event.target.value = ''
    if (!file) return
    if (!BANNER_TYPES.includes(file.type)) { setFormError('Choose a PNG, JPG, or WebP banner image.'); return }
    if (file.size > 5 * 1024 * 1024) { setFormError('Banner images must be 5 MB or smaller.'); return }
    setFormError(''); setBanner(file); setRemoveBanner(false); setDirty(true)
  }

  const submit = async (event) => {
    event.preventDefault()
    setFormError('')
    if (!values.title.trim()) { setFormError('Enter a course name.'); return }
    if (!values.description.trim()) { setFormError('Add a course description for students.'); return }
    if (values.starts_on && values.ends_on && values.ends_on < values.starts_on) {
      setFormError('The course end date must be on or after its start date.'); return
    }
    const resources = values.resources.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
    const invalidLink = resources.find((link) => !/^https?:\/\/\S+$/i.test(link))
    if (invalidLink) { setFormError(`"${invalidLink}" is not a full link. Start each link with http:// or https://.`); return }
    if (values.is_published && !item?.is_published && !window.confirm('Publish this course? Every student in the selected branches and years will be able to open it.')) return

    const payload = {
      ...values,
      title: values.title.trim(),
      short_description: values.short_description.trim(),
      description: values.description.trim(),
      instructor: values.instructor === '' ? null : Number(values.instructor),
      starts_on: values.starts_on || null,
      ends_on: values.ends_on || null,
      resources,
    }
    setBusy(true)
    let saved = null
    try {
      saved = await portalApi(item ? `/api/courses/${item.id}/` : '/api/courses/', {
        method: item ? 'PATCH' : 'POST',
        body: JSON.stringify(payload),
      })
      if (banner) {
        const form = new FormData()
        form.append('banner', banner)
        saved = await portalApi(`/api/courses/${saved.id}/banner/`, { method: 'POST', body: form })
      } else if (removeBanner && item?.banner_download) {
        saved = await portalApi(`/api/courses/${saved.id}/banner/`, { method: 'DELETE' })
      }
      let message = item ? 'Course updated.' : 'Course created. Add its curriculum, timetable, tests, and tasks next.'
      if (pdf && pdfChoices && (pdfChoices.modules || pdfChoices.tasks || pdfChoices.attach)) {
        try {
          const outcome = await importCurriculum(saved.id, pdf.result, pdf.file, pdfChoices)
          message = `${item ? 'Course updated.' : 'Course created.'} ${importMessage(outcome, pdfChoices)}`.trim()
        } catch (importError) {
          message = `${item ? 'Course updated' : 'Course created'}, but the curriculum from the PDF was not added: ${importError.message} Use “Import from PDF” in the Curriculum tab to try again.`
        }
      }
      setDirty(false)
      onSaved(saved, message)
    } catch (saveError) {
      if (saved && !item) {
        setDirty(false)
        onSaved(saved, `Course created, but the banner was not uploaded: ${saveError.message}`)
      } else {
        setFormError(saveError.message || 'The course could not be saved.')
      }
    } finally {
      setBusy(false)
    }
  }

  const currentBanner = bannerPreview || (!removeBanner && item?.banner_download) || ''

  return (
    <form className="portal-editor course-editor" onSubmit={submit}>
      <div className="portal-editor-heading">
        <div>
          <span className="portal-kicker">{item ? 'UPDATE COURSE' : 'CREATE & ASSIGN COURSE'}</span>
          <h3>{item ? item.title : 'New course'}</h3>
          <p>Describe the course, choose its instructor, and assign it to the branches and years that should study it.</p>
        </div>
        <button type="button" className="portal-icon-button" onClick={cancel} aria-label="Close editor"><X size={18} /></button>
      </div>

      <div className="portal-editor-grid">
        <div className="course-pdf-autofill portal-editor-wide">
          <CurriculumPdfPicker onRead={applyPdf} disabled={busy} />
          {pdf && pdfChoices && (
            <CurriculumImportPreview
              result={pdf.result}
              file={pdf.file}
              choices={pdfChoices}
              onChange={setPdfChoices}
              startsOn={values.starts_on}
              onDiscard={discardPdf}
              detailsApplied={pdf.detailsApplied}
              existing={item?.stats}
            />
          )}
        </div>
        <label className="portal-editor-wide">Course name
          <input required maxLength={180} value={values.title} onChange={(event) => update('title', event.target.value)} placeholder="e.g. Full Stack Web Development" />
        </label>
        <label className="portal-editor-wide">Short description <span className="course-field-hint">Shown on course cards · up to 240 characters</span>
          <input maxLength={240} value={values.short_description} onChange={(event) => update('short_description', event.target.value)} placeholder="One sentence students will see first." />
        </label>
        <label className="portal-editor-wide">Course description
          <textarea required rows={Math.min(14, Math.max(4, values.description.split('\n').length + 1))} value={values.description} onChange={(event) => update('description', event.target.value)} placeholder="What students will learn, outcomes, and prerequisites." />
        </label>
        <label>Course instructor
          <select value={values.instructor} onChange={(event) => update('instructor', event.target.value)}>
            <option value="">Not assigned</option>
            {options.instructors.map((lead) => <option key={lead.id} value={lead.id}>{lead.full_name}</option>)}
          </select>
        </label>
        <div className="course-editor-dates">
          <label>Starts on<input type="date" value={values.starts_on} onChange={(event) => changeStart(event.target.value)} /></label>
          <label>Ends on{durationWeeks > 0 && <span className="course-field-hint">{durationWeeks} weeks from the PDF</span>}<input type="date" min={values.starts_on || undefined} value={values.ends_on} onChange={(event) => update('ends_on', event.target.value)} /></label>
        </div>

        <ChoiceChips
          legend="Eligible branches"
          hint="Only students who confirmed one of these branches can open the course."
          allLabel="All branches"
          options={options.branches}
          selected={values.eligible_branches}
          onChange={(next) => update('eligible_branches', next)}
        />
        <ChoiceChips
          legend="Eligible years"
          hint="Combine with branches, e.g. CSE (AI&ML) · 3rd year."
          allLabel="All years"
          options={options.years}
          selected={values.eligible_years}
          onChange={(next) => update('eligible_years', next)}
          format={yearLabel}
        />

        <div className="course-banner-field portal-editor-wide">
          <span>Course banner <span className="course-field-hint">16:9 landscape (e.g. 1600 × 900) · PNG, JPG, or WebP · up to 5 MB · optional</span></span>
          <div className="course-banner-picker">
            {currentBanner
              ? <img src={currentBanner} alt="Course banner preview" />
              : <div className="course-banner-empty"><ImagePlus size={22} /><small>No banner selected</small></div>}
            <div className="course-banner-actions">
              <label className="portal-secondary-button course-file-button">
                {currentBanner ? 'Replace image' : 'Choose image'}
                <input type="file" accept={BANNER_TYPES.join(',')} onChange={chooseBanner} />
              </label>
              {currentBanner && (
                <button type="button" className="portal-small-button portal-danger-button" onClick={() => { setBanner(null); setRemoveBanner(true); setDirty(true) }}>Remove</button>
              )}
            </div>
          </div>
        </div>

        <label className="portal-editor-wide">Quick reference links <span className="course-field-hint">Optional · one full link per line · upload files in Curriculum &amp; materials</span>
          <textarea rows={2} value={values.resources} onChange={(event) => update('resources', event.target.value)} placeholder="https://" />
        </label>
        <label className="portal-publish-toggle">
          <input type="checkbox" checked={values.is_published} onChange={(event) => update('is_published', event.target.checked)} />
          Publish for eligible students
        </label>
      </div>

      {formError && <p className="portal-error" role="alert">{formError}</p>}
      <div className="portal-editor-actions">
        <button type="button" className="portal-secondary-button" onClick={cancel}>Cancel</button>
        <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Saving…' : item ? 'Save changes' : 'Create course'}</button>
      </div>
    </form>
  )
}
