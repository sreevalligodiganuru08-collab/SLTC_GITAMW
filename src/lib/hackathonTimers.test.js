import test from 'node:test'
import assert from 'node:assert/strict'
import { buildHackathonTimers, countdownParts, hackathonPhase, timerUrgency } from './hackathonTimers.js'

const NOW = Date.parse('2026-12-27T12:00:00Z')
const at = (hours) => new Date(NOW + hours * 3600000).toISOString()

const hackathon = (overrides = {}) => ({
  id: 1, title: 'Sprint', is_published: true, allow_teams: true,
  registration_opens_at: at(-48), registration_deadline: at(5),
  problem_statement_reveal_at: at(10), starts_at: at(12), ends_at: at(60),
  rounds: [
    { name: 'Idea', starts_at: at(12), ends_at: at(30), submission_deadline: at(30) },
    { name: 'Build', starts_at: at(31), ends_at: at(59), submission_deadline: at(58) },
  ],
  ...overrides,
})

test('phase follows the schedule', () => {
  assert.equal(hackathonPhase(hackathon(), NOW).key, 'registration')
  assert.equal(hackathonPhase(hackathon({ registration_opens_at: at(2) }), NOW).key, 'upcoming')
  assert.equal(hackathonPhase(hackathon({ starts_at: at(-1) }), NOW).key, 'live')
  assert.equal(hackathonPhase(hackathon({ ends_at: at(-1) }), NOW).key, 'completed')
  assert.equal(hackathonPhase(hackathon({ is_published: false }), NOW).key, 'draft')
})

test('a live phase names the open round', () => {
  const phase = hackathonPhase(hackathon({ starts_at: at(-2), rounds: [{ name: 'Idea', starts_at: at(-2), submission_deadline: at(3) }] }), NOW)
  assert.match(phase.detail, /^Idea open · due/)
})

test('registered students get the whole schedule, soonest first', () => {
  const timers = buildHackathonTimers([hackathon()], [{ hackathon: { id: 1 } }], NOW)
  assert.deepEqual(timers.map((timer) => timer.kind), ['registration', 'reveal', 'round', 'start', 'round'])
  assert.ok(timers.every((timer, index) => index === 0 || timers[index - 1].at <= timer.at))
})

test('an open round shows its submission deadline', () => {
  const timers = buildHackathonTimers([hackathon({ starts_at: at(-3), registration_deadline: at(-4), problem_statement_reveal_at: at(-3), rounds: [{ name: 'Idea', starts_at: at(-3), submission_deadline: at(2) }] })], [{ hackathon: { id: 1 } }], NOW)
  assert.deepEqual(timers.map((timer) => timer.label), ['Round 1 · Idea submissions close'])
})

test('students not registered only see an open registration deadline', () => {
  assert.deepEqual(buildHackathonTimers([hackathon()], [], NOW).map((timer) => timer.kind), ['registration'])
  assert.deepEqual(buildHackathonTimers([hackathon({ registration_opens_at: at(1) })], [], NOW), [])
})

test('finished and unpublished hackathons have no timers', () => {
  assert.deepEqual(buildHackathonTimers([hackathon({ ends_at: at(-1) })], [{ hackathon: { id: 1 } }], NOW), [])
  assert.deepEqual(buildHackathonTimers([hackathon({ is_published: false })], [{ hackathon: { id: 1 } }], NOW), [])
})

test('countdown parts and urgency', () => {
  assert.deepEqual(countdownParts(90061000), { days: 1, hours: 1, minutes: 1, seconds: 1 })
  assert.deepEqual(countdownParts(-5), { days: 0, hours: 0, minutes: 0, seconds: 0 })
  assert.equal(timerUrgency(30 * 60000), 'urgent')
  assert.equal(timerUrgency(5 * 3600000), 'soon')
  assert.equal(timerUrgency(48 * 3600000), 'calm')
})

test('display state follows each timer through zero', async () => {
  const { timerDisplayState } = await import('./hackathonTimers.js')
  const reveal = { kind: 'reveal' }
  assert.equal(timerDisplayState(reveal, 60000).label, 'Locked')
  assert.equal(timerDisplayState(reveal, 0).label, 'Unlocked')
  assert.equal(timerDisplayState({ kind: 'round' }, 60000).tone, 'upcoming')
  assert.equal(timerDisplayState({ kind: 'round' }, -1).label, 'Now open')
  assert.equal(timerDisplayState({ kind: 'deadline' }, 5 * 3600000).label, 'Active')
  assert.equal(timerDisplayState({ kind: 'deadline' }, 20 * 60000).label, 'Ending soon')
  assert.equal(timerDisplayState({ kind: 'deadline' }, 0).label, 'Ended')
  assert.equal(timerDisplayState({ kind: 'registration' }, 0).label, 'Closed')
})

test('progress uses the window start when one exists', async () => {
  const { timerProgress } = await import('./hackathonTimers.js')
  assert.equal(timerProgress({ from: 0, at: 100 }, 25), 0.25)
  assert.equal(timerProgress({ from: 0, at: 100 }, 500), 1)
  assert.equal(timerProgress({ from: null, at: 100 }, 25), null)
})

test('timers carry the start of their window', () => {
  const timers = buildHackathonTimers([hackathon({ starts_at: at(-3), registration_deadline: at(-4), problem_statement_reveal_at: at(-3), rounds: [{ name: 'Idea', starts_at: at(-3), submission_deadline: at(2) }] })], [{ hackathon: { id: 1 } }], NOW)
  assert.equal(timers[0].from, Date.parse(at(-3)))
})
