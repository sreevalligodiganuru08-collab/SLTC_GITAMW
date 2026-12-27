// Hackathon schedule helpers shared by the countdown dock and the hackathon cards.

const HOUR = 3600000
const DAY = 24 * HOUR

const time = (value) => {
  if (!value) return null
  const at = new Date(value).getTime()
  return Number.isFinite(at) ? at : null
}

function whenLabel(at) {
  return new Date(at).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
}

/**
 * The phase a hackathon is in right now, for the status highlight on cards.
 * key: completed | live | registration | upcoming | draft
 */
export function hackathonPhase(hackathon, now = Date.now()) {
  if (!hackathon) return { key: 'upcoming', label: 'Upcoming', detail: '' }
  if (hackathon.is_published === false) return { key: 'draft', label: 'Unpublished', detail: 'Only leads can see this hackathon.' }
  const starts = time(hackathon.starts_at)
  const ends = time(hackathon.ends_at)
  const opens = time(hackathon.registration_opens_at)
  const closes = time(hackathon.registration_deadline)
  if (ends !== null && ends < now) return { key: 'completed', label: 'Completed', detail: `Ended ${whenLabel(ends)}` }
  if (starts !== null && starts <= now) {
    const round = (hackathon.rounds || []).find((entry) => {
      const roundStart = time(entry.starts_at)
      const deadline = time(entry.submission_deadline)
      return roundStart !== null && deadline !== null && roundStart <= now && now < deadline
    })
    return { key: 'live', label: 'Live now', detail: round ? `${round.name || 'Round'} open · due ${whenLabel(time(round.submission_deadline))}` : ends !== null ? `Ends ${whenLabel(ends)}` : '' }
  }
  if (closes !== null && closes > now && (opens === null || opens <= now)) return { key: 'registration', label: 'Registration open', detail: `Closes ${whenLabel(closes)}` }
  if (opens !== null && opens > now) return { key: 'upcoming', label: 'Upcoming', detail: `Registration opens ${whenLabel(opens)}` }
  return { key: 'upcoming', label: 'Upcoming', detail: starts !== null ? `Starts ${whenLabel(starts)}` : '' }
}

/**
 * Upcoming moments a student should watch, soonest first.
 * Hackathons the student is registered in show their whole schedule; open hackathons
 * they have not joined show only the registration deadline.
 */
export function buildHackathonTimers(hackathons = [], registrations = [], now = Date.now()) {
  const registered = new Set((registrations || []).map((entry) => entry?.hackathon?.id ?? entry?.hackathon).filter((id) => id != null))
  const timers = []
  for (const hackathon of hackathons || []) {
    if (!hackathon || hackathon.is_published === false) continue
    const ends = time(hackathon.ends_at)
    if (ends !== null && ends <= now) continue
    const title = hackathon.title || 'Hackathon'
    // `from` is when the window being counted down began (for progress bars); null when there is none.
    const add = (at, kind, label, short, from = null) => {
      if (at === null || at <= now) return
      timers.push({ id: `${hackathon.id}-${kind}-${label}`, hackathonId: hackathon.id, hackathonTitle: title, at, from: from !== null && from < at ? from : null, kind, label, short: short || label, when: whenLabel(at) })
    }
    const starts = time(hackathon.starts_at)
    const opens = time(hackathon.registration_opens_at)
    const closes = time(hackathon.registration_deadline)
    if (!registered.has(hackathon.id)) {
      if (opens === null || opens <= now) add(closes, 'registration', 'Registration closes', 'Registration', opens)
      continue
    }
    if (hackathon.allow_teams) add(closes, 'registration', 'Team registration closes', 'Team registration', opens)
    add(time(hackathon.problem_statement_reveal_at), 'reveal', 'Problem statements unlock', 'Problems unlock')
    let roundPending = false
    ;(hackathon.rounds || []).forEach((round, index) => {
      const name = round.name ? `Round ${index + 1} · ${round.name}` : `Round ${index + 1}`
      const roundStart = time(round.starts_at)
      const deadline = time(round.submission_deadline)
      if (roundStart !== null && roundStart > now) { add(roundStart, 'round', `${name} opens`, `Round ${index + 1} opens`); roundPending = true }
      else if (deadline !== null && deadline > now) { add(deadline, 'deadline', `${name} submissions close`, `Round ${index + 1} due`, roundStart); roundPending = true }
    })
    if (starts !== null && starts > now) add(starts, 'start', 'Hackathon starts', 'Starts')
    else if (!roundPending) add(ends, 'end', 'Hackathon ends', 'Ends', starts)
  }
  return timers.sort((a, b) => a.at - b.at)
}

export function countdownParts(ms) {
  const total = Math.max(0, Math.floor(ms / 1000))
  return { days: Math.floor(total / 86400), hours: Math.floor((total % 86400) / 3600), minutes: Math.floor((total % 3600) / 60), seconds: total % 60 }
}

/** urgent under an hour, soon under a day, otherwise calm. */
export function timerUrgency(ms) {
  if (ms <= HOUR) return 'urgent'
  if (ms <= DAY) return 'soon'
  return 'calm'
}

/**
 * How a timer should be labelled right now (display only; schedules are not changed).
 * tone matches the SLTC status badges; `reached` is true once the countdown hits zero.
 *   reveal ......... Locked → Unlocked
 *   round / start .. Upcoming → Now open / Live now
 *   deadline / end / registration .. Open|Live → Ending soon (≤ 1 h) → Ended / Closed
 */
export function timerDisplayState(timer, leftMs) {
  const reached = leftMs <= 0
  switch (timer.kind) {
    case 'reveal': return reached ? { key: 'unlocked', tone: 'registration', label: 'Unlocked', reached } : { key: 'locked', tone: 'closed', label: 'Locked', reached }
    case 'round': return reached ? { key: 'live', tone: 'live', label: 'Now open', reached } : { key: 'upcoming', tone: 'upcoming', label: 'Upcoming', reached }
    case 'start': return reached ? { key: 'live', tone: 'live', label: 'Live now', reached } : { key: 'upcoming', tone: 'upcoming', label: 'Upcoming', reached }
    case 'registration':
      if (reached) return { key: 'closed', tone: 'closed', label: 'Closed', reached }
      return leftMs <= HOUR ? { key: 'ending', tone: 'pending', label: 'Ending soon', reached } : { key: 'live', tone: 'live', label: 'Open', reached }
    default:
      if (reached) return { key: 'ended', tone: 'completed', label: 'Ended', reached }
      return leftMs <= HOUR ? { key: 'ending', tone: 'pending', label: 'Ending soon', reached } : { key: 'live', tone: 'live', label: 'Active', reached }
  }
}

/** Share of the window already elapsed (0–1), or null when the timer has no start. */
export function timerProgress(timer, now = Date.now()) {
  if (timer.from == null || !(timer.at > timer.from)) return null
  return Math.min(1, Math.max(0, (now - timer.from) / (timer.at - timer.from)))
}
