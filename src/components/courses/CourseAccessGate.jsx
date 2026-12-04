import { useState } from 'react'
import { GraduationCap, ShieldCheck } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { yearLabel } from './courseUtils.jsx'

/** Branch & year verification shown before a student can see any course. */
export default function CourseAccessGate({ access, onConfirmed }) {
  const [branch, setBranch] = useState('')
  const [year, setYear] = useState('')
  const [rollNumber, setRollNumber] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (event) => {
    event.preventDefault()
    if (!branch || !year) { setError('Choose your branch and year of study.'); return }
    if (!window.confirm(`Confirm ${branch} · ${yearLabel(Number(year))}? Only an SLTC Lead can change this later.`)) return
    setBusy(true); setError('')
    try {
      const result = await portalApi('/api/courses/access/', {
        method: 'POST',
        body: JSON.stringify({ branch, year_of_study: Number(year), roll_number: rollNumber.trim() }),
      })
      onConfirmed(result)
    } catch (submitError) {
      setError(submitError.message || 'Your details could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="course-access-gate">
      <div className="course-access-copy">
        <span className="course-access-icon"><ShieldCheck size={24} /></span>
        <span className="portal-kicker">ACCESS CONTROL</span>
        <h2>Confirm your branch and year</h2>
        <p>SLTC courses are assigned to specific branches and years. Confirm yours once to see the courses meant for you.</p>
        <ul>
          <li><GraduationCap size={16} /> Courses, schedules, tests and tasks open automatically for your cohort.</li>
          <li><ShieldCheck size={16} /> After you confirm, only an SLTC Lead can correct these details.</li>
        </ul>
      </div>
      <form className="course-access-form" onSubmit={submit}>
        <label>Branch
          <select required value={branch} onChange={(event) => setBranch(event.target.value)}>
            <option value="">Select your branch</option>
            {access.branches.map((item) => <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        <label>Year of study
          <select required value={year} onChange={(event) => setYear(event.target.value)}>
            <option value="">Select your year</option>
            {access.years.map((item) => <option key={item} value={item}>{yearLabel(item)}</option>)}
          </select>
        </label>
        <label>Roll / hall ticket number <span className="course-field-hint">Optional · printed on your certificate</span>
          <input maxLength={40} value={rollNumber} onChange={(event) => setRollNumber(event.target.value)} placeholder="e.g. 23AB1A6601" />
        </label>
        {error && <p className="portal-error" role="alert">{error}</p>}
        <button type="submit" className="portal-primary-button" disabled={busy}>{busy ? 'Verifying…' : 'Confirm and view my courses'}</button>
      </form>
    </section>
  )
}
