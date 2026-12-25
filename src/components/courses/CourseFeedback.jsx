import { useState } from 'react'
import { MessageSquareQuote, Star, ThumbsDown, ThumbsUp } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import FeedbackFormCard from '../feedback/FeedbackFormCard.jsx'
import FeedbackManager from '../feedback/FeedbackManager.jsx'
import { EmptyPanel, PACE_LABELS, cohortLabel, dateLabel, jsonBody, useCourseAction, useCourseData } from './courseUtils.jsx'

const RATING_WORDS = { 1: 'Poor', 2: 'Fair', 3: 'Good', 4: 'Very good', 5: 'Excellent' }

function StarRating({ label, value, onChange }) {
  const [hover, setHover] = useState(0)
  const shown = hover || value
  return (
    <fieldset className="course-stars">
      <legend>{label}</legend>
      <div role="radiogroup" aria-label={label} onMouseLeave={() => setHover(0)}>
        {[1, 2, 3, 4, 5].map((score) => (
          <label key={score} className={score <= shown ? 'is-on' : ''} onMouseEnter={() => setHover(score)}>
            <input type="radio" name={label} value={score} checked={value === score} onChange={() => onChange(score)} />
            <Star size={26} aria-hidden="true" />
            <span className="course-sr-only">{score} star{score === 1 ? '' : 's'} · {RATING_WORDS[score]}</span>
          </label>
        ))}
        <small>{shown ? RATING_WORDS[shown] : 'Choose a rating'}</small>
      </div>
    </fieldset>
  )
}

function ReadOnlyStars({ value }) {
  return (
    <span className="course-stars-static" aria-label={`${value} out of 5`}>
      {[1, 2, 3, 4, 5].map((score) => <Star key={score} size={14} className={score <= Math.round(value) ? 'is-on' : ''} aria-hidden="true" />)}
    </span>
  )
}

/* ------------------------------------------------------------------ student */

function FeedbackForm({ course, existing, notify, onSaved, onCancel }) {
  const [values, setValues] = useState(() => ({
    rating: existing?.rating || 0,
    instructor_rating: existing?.instructor_rating || 0,
    pace: existing?.pace || 'just_right',
    highlights: existing?.highlights || '',
    improvements: existing?.improvements || '',
    would_recommend: existing?.would_recommend ?? true,
    is_anonymous: existing?.is_anonymous ?? false,
  }))
  const [error, setError] = useState('')
  const [busy, run] = useCourseAction(notify)
  const update = (key, value) => setValues((current) => ({ ...current, [key]: value }))

  const submit = async (event) => {
    event.preventDefault()
    if (!values.rating || !values.instructor_rating) { setError('Rate both the course and the instructor.'); return }
    setError('')
    const result = await run(() => portalApi(`/api/courses/${course.id}/feedback/`, {
      method: 'POST',
      ...jsonBody({ ...values, highlights: values.highlights.trim(), improvements: values.improvements.trim() }),
    }), existing ? 'Your feedback was updated.' : 'Thank you! Your feedback was submitted.')
    if (result.ok) onSaved(result.result.feedback)
  }

  return (
    <form className="course-section course-feedback-form" onSubmit={submit}>
      <div className="course-section-heading">
        <div><span className="portal-kicker">QUICK COURSE RATING</span><h3>How is {course.title} going?</h3><p>Your instructor uses this to improve the course. You can update your response at any time.</p></div>
      </div>
      <div className="course-feedback-ratings">
        <StarRating label="Overall course rating" value={values.rating} onChange={(value) => update('rating', value)} />
        <StarRating label="Instructor rating" value={values.instructor_rating} onChange={(value) => update('instructor_rating', value)} />
      </div>
      <fieldset className="course-choice-group">
        <legend>Pace of the course</legend>
        <div className="course-segmented">
          {Object.entries(PACE_LABELS).map(([key, label]) => (
            <button type="button" key={key} className={values.pace === key ? 'active' : ''} aria-pressed={values.pace === key} onClick={() => update('pace', key)}>{label}</button>
          ))}
        </div>
      </fieldset>
      <div className="course-form-grid">
        <label>What did you like most? <span className="course-field-hint">Optional</span><textarea rows={3} maxLength={3000} value={values.highlights} onChange={(event) => update('highlights', event.target.value)} /></label>
        <label>What should improve? <span className="course-field-hint">Optional</span><textarea rows={3} maxLength={3000} value={values.improvements} onChange={(event) => update('improvements', event.target.value)} /></label>
      </div>
      <fieldset className="course-choice-group">
        <legend>Would you recommend this course to a friend?</legend>
        <div className="course-segmented">
          <button type="button" className={values.would_recommend ? 'active' : ''} aria-pressed={values.would_recommend} onClick={() => update('would_recommend', true)}><ThumbsUp size={15} /> Yes</button>
          <button type="button" className={!values.would_recommend ? 'active' : ''} aria-pressed={!values.would_recommend} onClick={() => update('would_recommend', false)}><ThumbsDown size={15} /> Not yet</button>
        </div>
      </fieldset>
      <label className="course-check"><input type="checkbox" checked={values.is_anonymous} onChange={(event) => update('is_anonymous', event.target.checked)} /> Hide my name from the instructor</label>
      {error && <p className="portal-error" role="alert">{error}</p>}
      <div className="course-inline-actions">
        {onCancel && <button type="button" className="portal-secondary-button" onClick={onCancel}>Cancel</button>}
        <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Sending…' : existing ? 'Update feedback' : 'Submit feedback'}</button>
      </div>
    </form>
  )
}

function StudentFeedback({ course, notify }) {
  const feedback = useCourseData(`/api/courses/${course.id}/feedback/`)
  const [editing, setEditing] = useState(false)
  if (feedback.loading) return <div className="portal-loading-inline">Loading feedback…</div>
  if (feedback.error) return <EmptyPanel title="Feedback unavailable" detail={feedback.error} />
  const entry = feedback.data?.feedback
  const saved = (next) => { feedback.setData({ feedback: next }); setEditing(false) }
  if (!entry || editing) return <FeedbackForm course={course} existing={entry} notify={notify} onSaved={saved} onCancel={entry ? () => setEditing(false) : null} />
  return (
    <section className="course-section course-feedback-done">
      <div className="course-section-heading">
        <div><span className="portal-kicker">QUICK COURSE RATING</span><h3>Thanks for your feedback</h3><p>Submitted {dateLabel(entry.updated_at)}{entry.is_anonymous ? ' · your name is hidden from the instructor' : ''}.</p></div>
        <button type="button" className="portal-secondary-button" onClick={() => setEditing(true)}>Edit response</button>
      </div>
      <dl className="course-facts">
        <div><dt>Course</dt><dd><ReadOnlyStars value={entry.rating} /> {RATING_WORDS[entry.rating]}</dd></div>
        <div><dt>Instructor</dt><dd><ReadOnlyStars value={entry.instructor_rating} /> {RATING_WORDS[entry.instructor_rating]}</dd></div>
        <div><dt>Pace</dt><dd>{PACE_LABELS[entry.pace]}</dd></div>
        <div><dt>Recommend</dt><dd>{entry.would_recommend ? 'Yes' : 'Not yet'}</dd></div>
      </dl>
      {entry.highlights && <blockquote className="course-quote"><strong>What you liked</strong>{entry.highlights}</blockquote>}
      {entry.improvements && <blockquote className="course-quote"><strong>What should improve</strong>{entry.improvements}</blockquote>}
    </section>
  )
}

/* ------------------------------------------------------------------ lead */

function LeadFeedback({ course }) {
  const feedback = useCourseData(`/api/courses/${course.id}/feedback/`)
  if (feedback.loading) return <div className="portal-loading-inline">Loading feedback…</div>
  if (feedback.error) return <EmptyPanel title="Feedback unavailable" detail={feedback.error} />
  const { summary, entries } = feedback.data
  const comments = entries.filter((entry) => entry.highlights || entry.improvements)
  const maxBar = Math.max(1, ...Object.values(summary.distribution))
  const paceTotal = Math.max(1, Object.values(summary.pace).reduce((sum, value) => sum + value, 0))
  return (
    <div className="course-panel-stack">
      <section className="course-section">
        <div className="course-section-heading">
          <div><span className="portal-kicker">QUICK COURSE RATING</span><h3>What students are saying</h3><p>{summary.responses} of {summary.learners} eligible learner{summary.learners === 1 ? '' : 's'} responded.</p></div>
        </div>
        <div className="hackathon-overview-stats">
          <article><span>Responses</span><strong>{summary.responses}</strong></article>
          <article><span>Course rating</span><strong>{summary.average_rating ?? '—'}<small> / 5</small></strong></article>
          <article><span>Instructor rating</span><strong>{summary.average_instructor_rating ?? '—'}<small> / 5</small></strong></article>
          <article><span>Would recommend</span><strong>{summary.recommend_percent === null ? '—' : `${summary.recommend_percent}%`}</strong></article>
        </div>
      </section>
      {summary.responses === 0 ? (
        <EmptyPanel icon={MessageSquareQuote} title="No feedback yet" detail="Responses appear here as students fill in the feedback form." />
      ) : (
        <>
          <div className="hackathon-overview-grid">
            <section>
              <h3>Rating distribution</h3>
              <ul className="course-bars">
                {[5, 4, 3, 2, 1].map((score) => (
                  <li key={score}>
                    <span>{score} ★</span>
                    <span className="course-bar-track"><i style={{ width: `${(100 * summary.distribution[String(score)]) / maxBar}%` }} /></span>
                    <small>{summary.distribution[String(score)]}</small>
                  </li>
                ))}
              </ul>
            </section>
            <section>
              <h3>Pace</h3>
              <ul className="course-bars">
                {Object.entries(PACE_LABELS).map(([key, label]) => (
                  <li key={key}>
                    <span>{label}</span>
                    <span className="course-bar-track"><i style={{ width: `${(100 * (summary.pace[key] || 0)) / paceTotal}%` }} /></span>
                    <small>{summary.pace[key] || 0}</small>
                  </li>
                ))}
              </ul>
            </section>
          </div>
          <section className="course-section">
            <h4 className="course-subheading">Comments <span>{comments.length}</span></h4>
            {comments.length === 0 ? <p className="course-muted">Students rated the course without written comments.</p> : (
              <div className="course-comment-grid">
                {comments.map((entry) => (
                  <article key={entry.id} className="course-comment">
                    <header>
                      <strong>{entry.student ? entry.student.full_name : 'Anonymous student'}</strong>
                      {entry.student && <small>{cohortLabel(entry.student.branch, entry.student.year_of_study)}</small>}
                      <ReadOnlyStars value={entry.rating} />
                    </header>
                    {entry.highlights && <p><em>Liked:</em> {entry.highlights}</p>}
                    {entry.improvements && <p><em>Improve:</em> {entry.improvements}</p>}
                    <small>{PACE_LABELS[entry.pace]} pace · {entry.would_recommend ? 'Recommends' : 'Does not recommend yet'} · {dateLabel(entry.updated_at)}</small>
                  </article>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}

export default function CourseFeedback({ course, isLead, notify }) {
  // The course's dynamic feedback form (the same system Bootcamps and Hackathons use),
  // followed by the course's quick rating, which feeds the course rating summary.
  const basePath = `/api/courses/${course.id}/feedback-form/`
  return (
    <div className="course-panel-stack">
      {isLead
        ? <FeedbackManager key={course.id} basePath={basePath} eventTitle={course.title} participantsLabel="Eligible learners" exportName={`course-${course.id}-feedback.csv`} />
        : <FeedbackFormCard key={course.id} basePath={basePath} eventTitle={course.title} />}
      {isLead ? <LeadFeedback course={course} /> : <StudentFeedback course={course} notify={notify} />}
    </div>
  )
}
