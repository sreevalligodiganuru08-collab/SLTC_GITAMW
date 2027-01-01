import { test } from 'node:test'
import assert from 'node:assert/strict'
import { buildReply, formatRange, itemStatus, matchIntent } from './gita.js'

test('recognises common student questions', () => {
  assert.equal(matchIntent('Are there any hackathons?'), 'hackathons')
  assert.equal(matchIntent('how do I sign up'), 'register')
  assert.equal(matchIntent('I want to join the bootcamp'), 'register')
  assert.equal(matchIntent('how to login'), 'login')
  assert.equal(matchIntent('I forgot my password'), 'forgot')
  assert.equal(matchIntent('what is happening now'), 'now')
  assert.equal(matchIntent('upcoming events'), 'upcoming')
  assert.equal(matchIntent('tell me about the college'), 'college')
  assert.equal(matchIntent('What is SLTC?'), 'sltc')
  assert.equal(matchIntent('bootcamps'), 'bootcamps')
  assert.equal(matchIntent('hello'), 'hello')
  assert.equal(matchIntent('I want to know about the college'), 'college')
  assert.equal(matchIntent('is anything live today?'), 'now')
  assert.equal(matchIntent('qwerty'), 'fallback')
})

const data = {
  courses: [{ kind: 'course', title: 'Python', phase: 'ongoing', starts: '2027-01-01', ends: null, registration_open: null }],
  bootcamps: [{ kind: 'bootcamp', title: 'Web', phase: 'upcoming', starts: '2027-02-01T09:00:00+05:30', ends: '2027-02-03T17:00:00+05:30', registration_open: true }],
  hackathons: [],
}

test('live answers use the published highlights', () => {
  assert.deepEqual(buildReply('now', { data }).items.map((i) => i.title), ['Python'])
  assert.deepEqual(buildReply('upcoming', { data }).items.map((i) => i.title), ['Web'])
  const hack = buildReply('hackathons', { data })
  assert.equal(hack.items, undefined)
  assert.match(hack.text, /no hackathons published right now/)
})

test('answers stay honest while loading or offline', () => {
  assert.equal(buildReply('now', { loading: true }).thinking, true)
  assert.match(buildReply('upcoming', { data: null }).text, /couldn't load/)
})

test('date ranges and status labels', () => {
  assert.equal(formatRange('2027-01-05', '2027-01-05'), '5 Jan 2027')
  assert.equal(formatRange('2027-01-05', '2027-01-09'), '5 Jan – 9 Jan 2027')
  assert.equal(formatRange(null, null), 'Dates shared in the portal')
  assert.equal(itemStatus({ kind: 'bootcamp', registration_open: true }), 'Registration open')
  assert.equal(itemStatus({ kind: 'hackathon', registration_full: true }), 'Registration full')
  assert.equal(itemStatus({ kind: 'course', phase: 'upcoming' }), 'Starts soon')
})
