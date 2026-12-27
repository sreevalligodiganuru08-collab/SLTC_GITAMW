import { useEffect, useMemo, useState } from 'react'
import { AlarmClock, ChevronDown, ChevronUp, Minus } from 'lucide-react'
import { buildHackathonTimers, countdownParts, timerUrgency } from '../lib/hackathonTimers'

const STORAGE_KEY = 'sltc-countdowns-minimized'

function readMinimized() {
  try { return localStorage.getItem(STORAGE_KEY) === '1' } catch { return false }
}

function Countdown({ ms }) {
  const parts = countdownParts(ms)
  return (
    <span className="countdown-digits" aria-hidden="true">
      {parts.days > 0 && <><b>{parts.days}</b><i>d</i></>}
      <b>{String(parts.hours).padStart(2, '0')}</b><i>h</i>
      <b>{String(parts.minutes).padStart(2, '0')}</b><i>m</i>
      <b>{String(parts.seconds).padStart(2, '0')}</b><i>s</i>
    </span>
  )
}

function spoken(ms) {
  const { days, hours, minutes } = countdownParts(ms)
  return [days && `${days} days`, hours && `${hours} hours`, `${minutes} minutes`].filter(Boolean).join(' ')
}

/**
 * Countdowns for the hackathons a student takes part in (and open registrations they
 * have not joined yet). Fixed at the top right of every portal tab, so it stays in
 * place while the student moves between tabs.
 */
export default function HackathonCountdowns({ hackathons, registrations, onOpen }) {
  const [now, setNow] = useState(() => Date.now())
  const [minimized, setMinimized] = useState(readMinimized)
  const [expanded, setExpanded] = useState(false)

  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [])

  // Timers are rebuilt at most once a minute, or when the data changes; digits tick every second.
  const minute = Math.floor(now / 60000)
  const timers = useMemo(
    () => buildHackathonTimers(hackathons, registrations, minute * 60000),
    [hackathons, registrations, minute],
  ).filter((timer) => timer.at > now)

  useEffect(() => {
    const root = document.documentElement
    if (timers.length) root.setAttribute('data-sltc-timers', minimized ? 'mini' : 'open')
    else root.removeAttribute('data-sltc-timers')
    return () => root.removeAttribute('data-sltc-timers')
  }, [timers.length, minimized])

  if (!timers.length) return null

  const setMini = (value) => {
    setMinimized(value)
    try { localStorage.setItem(STORAGE_KEY, value ? '1' : '0') } catch { /* storage unavailable */ }
  }
  const [featured, ...rest] = timers
  const featuredUrgency = timerUrgency(featured.at - now)

  if (minimized) {
    return (
      <button type="button" className={`countdown-pill urgency-${featuredUrgency}`} onClick={() => setMini(false)} aria-label={`${featured.label} for ${featured.hackathonTitle} in ${spoken(featured.at - now)}. Show timers`}>
        <AlarmClock size={15} />
        <span className="countdown-pill-label">{featured.short}</span>
        <Countdown ms={featured.at - now} />
        {rest.length > 0 && <span className="countdown-pill-more">+{rest.length}</span>}
      </button>
    )
  }

  const row = (timer) => {
    const left = timer.at - now
    return (
      <li key={timer.id}>
        <button type="button" className={`countdown-row urgency-${timerUrgency(left)} kind-${timer.kind}`} onClick={() => onOpen?.(timer.hackathonId)} aria-label={`${timer.label}, ${timer.hackathonTitle}: ${spoken(left)} left`}>
          <span className="countdown-row-copy"><strong>{timer.label}</strong><small>{timer.hackathonTitle}</small></span>
          <Countdown ms={left} />
        </button>
      </li>
    )
  }

  return (
    <aside className={`countdown-dock urgency-${featuredUrgency}`} aria-label="Hackathon timers">
      <header className="countdown-dock-head">
        <span><AlarmClock size={15} /> Hackathon timers</span>
        <button type="button" onClick={() => setMini(true)} aria-label="Minimise timers"><Minus size={15} /></button>
      </header>
      <button type="button" className={`countdown-featured kind-${featured.kind}`} onClick={() => onOpen?.(featured.hackathonId)} aria-label={`${featured.label}, ${featured.hackathonTitle}: ${spoken(featured.at - now)} left. Open hackathon`}>
        <span className="countdown-featured-label">{featured.label}</span>
        <Countdown ms={featured.at - now} />
        <span className="countdown-featured-meta">{featured.hackathonTitle} · {featured.when}</span>
      </button>
      {rest.length > 0 && (
        <>
          {expanded && <ul className="countdown-list">{rest.map(row)}</ul>}
          <button type="button" className="countdown-toggle" onClick={() => setExpanded((value) => !value)} aria-expanded={expanded}>
            {expanded ? <><ChevronUp size={14} /> Show less</> : <><ChevronDown size={14} /> {rest.length} more timer{rest.length === 1 ? '' : 's'}</>}
          </button>
        </>
      )}
    </aside>
  )
}
