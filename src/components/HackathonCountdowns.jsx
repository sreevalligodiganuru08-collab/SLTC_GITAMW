import { useEffect, useMemo, useRef, useState } from 'react'
import { AlarmClock, CalendarClock, ChevronDown, Flag, Hourglass, Lock, LockOpen, Minus, Send, UserPlus } from 'lucide-react'
import { buildHackathonTimers, countdownParts, timerDisplayState, timerProgress } from '../lib/hackathonTimers'
import StatusBadge from './StatusBadge.jsx'

const MINIMIZED_KEY = 'sltc-countdowns-minimized'
const COLLAPSED_KEY = 'sltc-countdowns-collapsed'
// A timer that reaches zero stays on screen briefly with its new status before it leaves.
const REACHED_GRACE_MS = 60000
const KIND_ICONS = { reveal: Lock, round: CalendarClock, deadline: Send, registration: UserPlus, start: Flag, end: Hourglass }
const STATE_ICONS = { locked: Lock, unlocked: LockOpen }

function readFlag(key) {
  try { return localStorage.getItem(key) === '1' } catch { return false }
}
function writeFlag(key, value) {
  try { localStorage.setItem(key, value ? '1' : '0') } catch { /* storage unavailable */ }
}

/** Ticks on each wall-clock second (not every 1000 ms from mount), so digits never drift. */
function useSecondClock() {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    let timeout
    const tick = () => {
      setNow(Date.now())
      timeout = window.setTimeout(tick, 1000 - (Date.now() % 1000) + 5)
    }
    timeout = window.setTimeout(tick, 1000 - (Date.now() % 1000) + 5)
    const resync = () => { if (document.visibilityState === 'visible') setNow(Date.now()) }
    document.addEventListener('visibilitychange', resync)
    return () => { window.clearTimeout(timeout); document.removeEventListener('visibilitychange', resync) }
  }, [])
  return now
}

const pad = (value) => String(value).padStart(2, '0')

function spoken(ms) {
  const { days, hours, minutes } = countdownParts(ms)
  return [days && `${days} days`, hours && `${hours} hours`, `${minutes} minutes`].filter(Boolean).join(' ')
}

/** One tile; the number re-mounts when it changes, which plays a short slide-in. */
function Tile({ value, label, accent = false }) {
  return (
    <span className={`cd-tile${accent ? ' is-seconds' : ''}`}>
      <span className="cd-tile-num"><span key={value}>{value}</span></span>
      <small>{label}</small>
    </span>
  )
}

function Tiles({ ms }) {
  const { days, hours, minutes, seconds } = countdownParts(ms)
  return (
    <div className="cd-tiles" aria-hidden="true">
      <Tile value={pad(days)} label="Days" />
      <Tile value={pad(hours)} label="Hours" />
      <Tile value={pad(minutes)} label="Minutes" />
      <Tile value={pad(seconds)} label="Seconds" accent />
    </div>
  )
}

function Compact({ ms }) {
  const { days, hours, minutes, seconds } = countdownParts(ms)
  return <span className="cd-compact" aria-hidden="true">{days > 0 && <><b>{days}</b><i>d</i> </>}<b>{pad(hours)}</b>:<b>{pad(minutes)}</b>:<b>{pad(seconds)}</b></span>
}

function Progress({ value }) {
  if (value === null) return null
  return <span className="cd-progress" role="presentation"><span style={{ width: `${Math.round(value * 1000) / 10}%` }} /></span>
}

/**
 * The student's event countdown: hackathons they take part in (and open registrations they
 * have not joined). Fixed at the top right of every portal tab (bottom on phones).
 */
export default function HackathonCountdowns({ hackathons, registrations, onOpen }) {
  const now = useSecondClock()
  const [minimized, setMinimized] = useState(() => readFlag(MINIMIZED_KEY))
  const [collapsed, setCollapsed] = useState(() => readFlag(COLLAPSED_KEY))
  const [expanded, setExpanded] = useState(false)
  const dockRef = useRef(null)

  // The schedule is rebuilt once a minute (or when data changes); digits tick every second.
  // It is built a grace period behind the clock so a timer that just reached zero is still
  // listed and can show its new status (Unlocked, Ended, ...) before it leaves.
  const minute = Math.floor(now / 60000)
  const all = useMemo(
    () => buildHackathonTimers(hackathons, registrations, minute * 60000 - REACHED_GRACE_MS),
    [hackathons, registrations, minute],
  )
  const timers = all
    .filter((timer) => timer.at > now - REACHED_GRACE_MS)
    .map((timer) => ({ ...timer, left: timer.at - now, state: timerDisplayState(timer, timer.at - now), progress: timerProgress(timer, now) }))
    // Running timers first (soonest first); ones that just reached zero sink to the end.
    .sort((a, b) => (a.state.reached - b.state.reached) || (a.at - b.at))

  const mode = !timers.length ? null : minimized ? 'mini' : collapsed ? 'collapsed' : 'open'
  useEffect(() => {
    const root = document.documentElement
    if (mode) root.setAttribute('data-sltc-timers', mode)
    else root.removeAttribute('data-sltc-timers')
    return () => root.removeAttribute('data-sltc-timers')
  }, [mode])

  // The extra timers close on Escape or a click elsewhere, so they never sit over the page.
  useEffect(() => {
    if (!expanded) return undefined
    const onKey = (event) => { if (event.key === 'Escape') setExpanded(false) }
    const onClick = (event) => { if (dockRef.current && !dockRef.current.contains(event.target)) setExpanded(false) }
    document.addEventListener('keydown', onKey)
    document.addEventListener('pointerdown', onClick)
    return () => { document.removeEventListener('keydown', onKey); document.removeEventListener('pointerdown', onClick) }
  }, [expanded])

  if (!timers.length) return null

  const setMini = (value) => { setMinimized(value); writeFlag(MINIMIZED_KEY, value); if (value) setExpanded(false) }
  const setFold = (value) => { setCollapsed(value); writeFlag(COLLAPSED_KEY, value); if (value) setExpanded(false) }
  const [featured, ...rest] = timers
  const featuredIcon = STATE_ICONS[featured.state.key]

  if (minimized) {
    return (
      <button type="button" className={`cd-pill state-${featured.state.key}`} onClick={() => setMini(false)} aria-label={`${featured.label} for ${featured.hackathonTitle}: ${featured.state.reached ? featured.state.label : `${spoken(featured.left)} left`}. Show timers`}>
        <AlarmClock size={15} />
        <span className="cd-pill-label">{featured.short}</span>
        {featured.state.reached ? <span className="cd-pill-state">{featured.state.label}</span> : <Compact ms={featured.left} />}
        {rest.length > 0 && <span className="cd-pill-more">+{rest.length}</span>}
      </button>
    )
  }

  return (
    <aside ref={dockRef} className={`cd-dock state-${featured.state.key}${collapsed ? ' is-collapsed' : ''}`} aria-label="Hackathon timers">
      <header className="cd-head">
        <span className="cd-title"><AlarmClock size={14} /> Event countdown</span>
        {collapsed && <span className="cd-head-peek">{featured.state.reached ? featured.state.label : <Compact ms={featured.left} />}</span>}
        <span className="cd-head-actions">
          <button type="button" className="cd-icon-button" onClick={() => setFold(!collapsed)} aria-expanded={!collapsed} aria-label={collapsed ? 'Expand timers' : 'Collapse timers'}>
            <ChevronDown size={15} className="cd-chevron" />
          </button>
          <button type="button" className="cd-icon-button" onClick={() => setMini(true)} aria-label="Minimise timers"><Minus size={15} /></button>
        </span>
      </header>

      <div className="cd-fold" aria-hidden={collapsed}>
        <div className="cd-fold-inner">
          <button type="button" className="cd-featured" tabIndex={collapsed ? -1 : 0} onClick={() => onOpen?.(featured.hackathonId)}
            aria-label={`${featured.label}, ${featured.hackathonTitle}: ${featured.state.reached ? featured.state.label : `${spoken(featured.left)} left`}. Open hackathon`}>
            <span className="cd-featured-top">
              <StatusBadge tone={featured.state.tone} label={featured.state.label} icon={featuredIcon} />
              <span className="cd-when">{featured.when}</span>
            </span>
            <strong className="cd-featured-label">{featured.label}</strong>
            <Tiles ms={featured.left} />
            <span className="cd-featured-meta">{featured.hackathonTitle}</span>
            <Progress value={featured.progress} />
          </button>

          {rest.length > 0 && (
            <>
              <div className={`cd-more${expanded ? ' is-open' : ''}`} aria-hidden={!expanded}>
                <ul className="cd-more-inner">
                  {rest.map((timer) => {
                    const KindIcon = KIND_ICONS[timer.kind] || CalendarClock
                    return (
                      <li key={timer.id}>
                        <button type="button" className={`cd-row state-${timer.state.key}`} tabIndex={expanded ? 0 : -1} onClick={() => onOpen?.(timer.hackathonId)}
                          aria-label={`${timer.label}, ${timer.hackathonTitle}: ${timer.state.reached ? timer.state.label : `${spoken(timer.left)} left`}`}>
                          <span className="cd-row-icon"><KindIcon size={14} /></span>
                          <span className="cd-row-copy"><strong>{timer.label}</strong><small>{timer.hackathonTitle}</small></span>
                          <span className="cd-row-side">
                            {timer.state.reached ? <StatusBadge tone={timer.state.tone} label={timer.state.label} icon={STATE_ICONS[timer.state.key]} /> : <Compact ms={timer.left} />}
                            {!timer.state.reached && timer.state.key === 'ending' && <StatusBadge tone="pending" label="Ending soon" />}
                          </span>
                          <Progress value={timer.progress} />
                        </button>
                      </li>
                    )
                  })}
                </ul>
              </div>
              <button type="button" className="cd-toggle" tabIndex={collapsed ? -1 : 0} onClick={() => setExpanded((value) => !value)} aria-expanded={expanded}>
                <ChevronDown size={14} className="cd-chevron" />
                {expanded ? 'Show less' : `${rest.length} more timer${rest.length === 1 ? '' : 's'}`}
              </button>
            </>
          )}
        </div>
      </div>
    </aside>
  )
}
