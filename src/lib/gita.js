// GITA's answers: a guided assistant, not a language model. It recognises a question by
// keywords, answers from the site's own content and the live public highlights
// (/api/public/highlights/), and points students to Login, Register or the right section.
// Pure functions so they can be unit tested.
import { activities, visionMission } from '../data/siteContent.js'

export const GITA_NAME = 'GITA'
export const GITA_MEANING = 'Guide for Information, Tech & Activities'

export const QUICK_TOPICS = [
  { intent: 'now', label: "What's happening now?" },
  { intent: 'upcoming', label: 'Upcoming events' },
  { intent: 'courses', label: 'Courses' },
  { intent: 'bootcamps', label: 'Bootcamps' },
  { intent: 'hackathons', label: 'Hackathons' },
  { intent: 'register', label: 'How do I register?' },
  { intent: 'login', label: 'How do I log in?' },
  { intent: 'college', label: 'About our college' },
  { intent: 'sltc', label: 'About SLTC' },
]

// First match wins, so the more specific topics come first.
const RULES = [
  ['forgot', /forgot|reset|lost.*password|password.*(forgot|reset|lost)/],
  ['certificates', /certificat|verify/],
  ['register', /regist|sign ?up|join|enrol|create (an )?account|new account|apply/],
  ['login', /log ?in|sign ?in|password|account|portal access/],
  ['hackathons', /hack|team|prize|problem statement/],
  ['bootcamps', /boot ?camp|workshop|sprint/],
  ['courses', /course|class|curriculum|module|learn/],
  ['mentoring', /mentor|training|session/],
  ['now', /\b(now|today|ongoing|live|current(ly)?|happening)\b/],
  ['upcoming', /\b(upcoming|next|soon|events?|schedule|calendar|when)\b/],
  ['college', /college|gitam|gouthami|institut|department|cse|ai ?& ?ml|aiml|hod|proddatur|campus/],
  ['team', /who (runs|leads|is)|lead(s|er)?\b|team|members?|founder/],
  ['sltc', /sltc|community|about|vision|mission|what is|motto/],
  ['thanks', /thank|thx|great|awesome|nice|cool/],
  ['hello', /^(hi|hello|hey|namaste|good (morning|afternoon|evening))\b/],
]

export function matchIntent(text) {
  const value = String(text || '').toLowerCase().trim()
  if (!value) return 'fallback'
  for (const [intent, pattern] of RULES) if (pattern.test(value)) return intent
  return 'fallback'
}

const activity = (id) => activities.find((item) => item.id === id)

const KIND_LABEL = { course: 'Course', bootcamp: 'Bootcamp', hackathon: 'Hackathon' }
export const kindLabel = (kind) => KIND_LABEL[kind] || 'Event'

// Course dates are plain dates (YYYY-MM-DD); events carry a time. Both shown in local time.
export function parseWhen(value) {
  if (!value) return null
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [y, m, d] = value.split('-').map(Number)
    return new Date(y, m - 1, d)
  }
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

export function formatRange(starts, ends, locale = 'en-IN') {
  const start = parseWhen(starts)
  const end = parseWhen(ends)
  const day = (date, withYear) => date.toLocaleDateString(locale, { day: 'numeric', month: 'short', ...(withYear ? { year: 'numeric' } : {}) })
  if (start && end) {
    const sameDay = start.toDateString() === end.toDateString()
    if (sameDay) return day(start, true)
    return `${day(start, start.getFullYear() !== end.getFullYear())} – ${day(end, true)}`
  }
  if (start) return `From ${day(start, true)}`
  if (end) return `Until ${day(end, true)}`
  return 'Dates shared in the portal'
}

export function allItems(data) {
  if (!data) return []
  return [...(data.courses || []), ...(data.bootcamps || []), ...(data.hackathons || [])]
}

const byStart = (a, b) => String(a.starts || '').localeCompare(String(b.starts || ''))

const LOGIN_ACTION = { type: 'login', label: 'Open Login' }
const REGISTER_ACTION = { type: 'login', label: 'Register / Log in' }
const scrollAction = (label, target) => ({ type: 'scroll', label, target })

const unavailable = (what) => ({
  text: `I couldn't load the latest ${what} just now. Log in to see everything published in the portal.`,
  actions: [LOGIN_ACTION],
})

function kindReply(kind, data, loading) {
  const id = `${kind}s`
  const info = activity(id)
  const how = {
    course: 'Courses are assigned by branch and year. Log in, add your branch and year in My Profile, then open Courses to enroll.',
    bootcamp: 'Log in as a Student, open Bootcamps and tap Register while registration is open.',
    hackathon: 'Log in as a Student, open Hackathons, then create a team (or join one with an invite code) or register solo, as the hackathon allows.',
  }[kind]
  if (loading) return { text: `${info.description} Let me check what's published…`, thinking: true }
  if (!data) return { ...unavailable(`${id}`), text: `${info.description} ${unavailable(id).text}` }
  const items = (data[id] || []).slice().sort((a, b) => (a.phase !== 'ongoing') - (b.phase !== 'ongoing') || byStart(a, b))
  if (!items.length) {
    return {
      text: `${info.description} There are no ${id} published right now — check back soon, and log in to get notified in the portal.`,
      note: how,
      actions: [REGISTER_ACTION],
    }
  }
  return {
    text: `${info.description} Here's what's on:`,
    items,
    note: how,
    actions: [REGISTER_ACTION],
  }
}

export function buildReply(intent, { data = null, loading = false } = {}) {
  switch (intent) {
    case 'hello':
      return { text: `Hello! I'm ${GITA_NAME}, the SLTC guide. What would you like to know?`, topics: true }
    case 'thanks':
      return { text: "You're welcome! Anything else I can help you find?", topics: true }
    case 'now': {
      if (loading) return { text: 'Checking what is happening right now…', thinking: true }
      if (!data) return unavailable('events')
      const ongoing = allItems(data).filter((item) => item.phase === 'ongoing').sort(byStart)
      if (ongoing.length) return { text: 'These are running right now:', items: ongoing.slice(0, 6), actions: [REGISTER_ACTION] }
      const next = allItems(data).filter((item) => item.phase === 'upcoming').sort(byStart).slice(0, 3)
      return next.length
        ? { text: 'Nothing is running at this moment, but these are coming up:', items: next, actions: [REGISTER_ACTION] }
        : { text: 'Nothing is published right now. New courses, bootcamps and hackathons appear here as soon as the SLTC team publishes them.', actions: [LOGIN_ACTION] }
    }
    case 'upcoming': {
      if (loading) return { text: 'Looking at the calendar…', thinking: true }
      if (!data) return unavailable('events')
      const upcoming = allItems(data).filter((item) => item.phase === 'upcoming').sort(byStart)
      if (upcoming.length) return { text: 'Coming up next:', items: upcoming.slice(0, 6), actions: [REGISTER_ACTION] }
      const ongoing = allItems(data).filter((item) => item.phase === 'ongoing').sort(byStart)
      return ongoing.length
        ? { text: "Nothing new is scheduled yet, but these are running now:", items: ongoing.slice(0, 4), actions: [REGISTER_ACTION] }
        : { text: 'No upcoming events are published yet — please check back soon.', actions: [LOGIN_ACTION] }
    }
    case 'courses':
      return kindReply('course', data, loading)
    case 'bootcamps':
      return kindReply('bootcamp', data, loading)
    case 'hackathons':
      return kindReply('hackathon', data, loading)
    case 'mentoring':
      return {
        text: `${activity('mentoring').description} Sessions are listed under Mentoring & Training in the portal, where you can join them after logging in.`,
        actions: [LOGIN_ACTION],
      }
    case 'register':
      return {
        text: 'Creating your SLTC account takes a minute:',
        steps: [
          'Tap Login at the top right.',
          'Choose Student, then tap Register at the bottom.',
          'Enter your full name, a username, your email and a password (at least 8 characters).',
          'Once you are in, open Courses, Bootcamps or Hackathons and register for what you like.',
        ],
        actions: [REGISTER_ACTION],
      }
    case 'login':
      return {
        text: 'To log in:',
        steps: [
          'Tap Login at the top right.',
          'Choose Student (or Lead if you run SLTC activities).',
          'Enter your username, email and password, then continue.',
        ],
        note: 'Forgot your password? Use “Forgot password?” in the same box.',
        actions: [LOGIN_ACTION],
      }
    case 'forgot':
      return {
        text: 'No worries. Tap Login, choose “Forgot password?”, and enter your email. You will get a link to set a new password.',
        actions: [LOGIN_ACTION],
      }
    case 'certificates':
      return {
        text: 'Certificates published to you appear under My Certificates in the portal. Anyone can check a certificate on its verification page using the certificate ID.',
        actions: [LOGIN_ACTION],
      }
    case 'college':
      return {
        text: 'SLTC began in the Department of Computer Science and Engineering (AI & ML) at Gouthami Institute of Technology and Management for Women (Autonomous), Proddatur. The department encourages students to explore emerging technologies and turn ideas into practical solutions.',
        actions: [scrollAction('Read the introduction', 'top')],
      }
    case 'sltc':
      return {
        text: `SLTC is a student-led technical community focused on practical learning, collaboration, innovation and building real-world skills. ${visionMission.vision.text} By Students. For Students. Together We Grow.`,
        actions: [scrollAction('About SLTC', 'about'), scrollAction('Our activities', 'activities')],
      }
    case 'team':
      return {
        text: 'SLTC is run by student leaders who guide technical learning, design, outreach and collaborative sessions.',
        actions: [scrollAction('Meet the team', 'team')],
      }
    default:
      return {
        text: "I'm still learning, so I may not know that one yet. I can help with these:",
        topics: true,
      }
  }
}

export function itemStatus(item) {
  if (item.kind === 'course') return item.phase === 'upcoming' ? 'Starts soon' : 'Open for enrollment'
  if (item.registration_full) return 'Registration full'
  if (item.registration_open) return 'Registration open'
  return item.phase === 'ongoing' ? 'In progress' : 'Registration not open'
}
