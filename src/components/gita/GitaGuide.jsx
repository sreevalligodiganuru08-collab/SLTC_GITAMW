import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { ArrowRight, BookOpen, CalendarDays, GraduationCap, SendHorizontal, Sparkles, X } from 'lucide-react'
import GitaRobot from './GitaRobot.jsx'
import {
  GITA_MEANING, GITA_NAME, QUICK_TOPICS, buildReply, formatRange, itemStatus, kindLabel, matchIntent,
} from '../../lib/gita.js'

/* ---------- shared state: one conversation for the inline guide and the floating panel ---------- */
const LIVE_INTENTS = new Set(['now', 'upcoming', 'courses', 'bootcamps', 'hackathons'])
let conversation = [{ id: 0, from: 'gita', intent: 'greet' }]
let nextId = 1
const listeners = new Set()
const emit = () => listeners.forEach((listener) => listener())
const subscribe = (listener) => { listeners.add(listener); return () => listeners.delete(listener) }
const snapshot = () => conversation
function ask(text, intent = matchIntent(text)) {
  conversation = [...conversation, { id: nextId++, from: 'me', text }, { id: nextId++, from: 'gita', intent }]
  emit()
}

/* ---------- public highlights, fetched once per page view ---------- */
let highlights = { data: null, loading: false, failed: false }
let request = null
const highlightListeners = new Set()
function loadHighlights() {
  if (request) return request
  highlights = { ...highlights, loading: true }
  request = fetch('/api/public/highlights/', { credentials: 'omit', headers: { Accept: 'application/json' } })
    .then((response) => (response.ok ? response.json() : Promise.reject(new Error(String(response.status)))))
    .then((data) => { highlights = { data, loading: false, failed: false } })
    .catch(() => { highlights = { data: null, loading: false, failed: true } })
    .finally(() => highlightListeners.forEach((listener) => listener()))
  highlightListeners.forEach((listener) => listener())
  return request
}
function useHighlights() {
  const state = useSyncExternalStore(
    (listener) => { highlightListeners.add(listener); return () => highlightListeners.delete(listener) },
    () => highlights,
  )
  useEffect(() => { loadHighlights() }, [])
  return state
}

const KIND_ICON = { course: BookOpen, bootcamp: GraduationCap, hackathon: Sparkles }

function EventCard({ item, onLogin }) {
  const Icon = KIND_ICON[item.kind] || CalendarDays
  const cta = item.kind === 'course' ? 'Log in to enroll' : item.registration_open ? 'Log in to register' : 'Log in for details'
  return (
    <li className={`gita-event gita-event-${item.kind}`}>
      <div className="gita-event-top">
        <span className="gita-event-kind"><Icon size={15} aria-hidden="true" />{kindLabel(item.kind)}</span>
        <span className={`gita-event-phase is-${item.phase}`}>{item.phase === 'ongoing' ? 'Ongoing' : 'Upcoming'}</span>
      </div>
      <strong>{item.title}</strong>
      {item.summary && <p>{item.summary}</p>}
      <div className="gita-event-meta">
        <span><CalendarDays size={14} aria-hidden="true" />{formatRange(item.starts, item.ends)}</span>
        <span className={item.registration_open ? 'is-open' : ''}>{itemStatus(item)}</span>
      </div>
      <button type="button" className="gita-event-cta" onClick={onLogin}>
        {cta} <ArrowRight size={14} aria-hidden="true" />
      </button>
    </li>
  )
}

function GitaMessage({ message, state, onAction, onLogin }) {
  if (message.from === 'me') return <div className="gita-msg gita-msg-me"><p>{message.text}</p></div>
  if (message.intent === 'greet') {
    return (
      <div className="gita-msg gita-msg-bot">
        <p>
          Hi! I'm <b>{GITA_NAME}</b>, SLTC's robot guide — short for <i>{GITA_MEANING}</i>. Ask me about our college,
          what's happening in SLTC, or how to register and log in.
        </p>
      </div>
    )
  }
  const reply = buildReply(message.intent, state)
  return (
    <div className="gita-msg gita-msg-bot">
      <p>{reply.text}</p>
      {reply.thinking && <span className="gita-typing" aria-label="GITA is checking"><i /><i /><i /></span>}
      {reply.steps && <ol className="gita-steps">{reply.steps.map((step) => <li key={step}>{step}</li>)}</ol>}
      {reply.items && (
        <ul className="gita-events">{reply.items.map((item) => <EventCard key={`${item.kind}-${item.id}`} item={item} onLogin={onLogin} />)}</ul>
      )}
      {reply.note && <p className="gita-note">{reply.note}</p>}
      {reply.actions && (
        <div className="gita-actions">
          {reply.actions.map((action) => (
            <button key={action.label} type="button" onClick={() => onAction(action)}>
              {action.label} <ArrowRight size={14} aria-hidden="true" />
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export function GitaChat({ variant = 'inline', onLogin, onClose }) {
  const messages = useSyncExternalStore(subscribe, snapshot)
  const state = useHighlights()
  const [draft, setDraft] = useState('')
  const [happy, setHappy] = useState(false)
  const logRef = useRef(null)
  const inputRef = useRef(null)
  const last = messages[messages.length - 1]
  const thinking = state.loading && last?.from === 'gita' && LIVE_INTENTS.has(last.intent)
  const mood = thinking ? 'thinking' : happy ? 'happy' : 'idle'

  useEffect(() => {
    const log = logRef.current
    if (log) log.scrollTop = log.scrollHeight
    if (messages.length < 2) return undefined
    setHappy(true)
    const timer = setTimeout(() => setHappy(false), 1600)
    return () => clearTimeout(timer)
  }, [messages.length, state.loading])

  useEffect(() => {
    if (variant === 'floating') inputRef.current?.focus({ preventScroll: true })
  }, [variant])

  const handleAction = (action) => {
    if (action.type === 'login') {
      onClose?.()
      onLogin?.()
    } else if (action.type === 'scroll') {
      onClose?.()
      document.getElementById(action.target)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }
  const openLogin = () => { onClose?.(); onLogin?.() }
  const submit = (event) => {
    event.preventDefault()
    const text = draft.trim()
    if (!text) return
    ask(text.slice(0, 200))
    setDraft('')
  }

  return (
    <section className={`gita gita-${variant}`} aria-label={`${GITA_NAME}, the SLTC guide`}>
      <header className="gita-head">
        <div className="gita-avatar"><GitaRobot mood={mood} /></div>
        <div className="gita-intro">
          <span className="gita-badge"><span aria-hidden="true" />SLTC student guide</span>
          <h3>Hi, I'm {GITA_NAME}</h3>
          <p>Your guide to our college, SLTC events and the portal.</p>
        </div>
        {onClose && (
          <button type="button" className="gita-close" onClick={onClose} aria-label="Close GITA">
            <X size={18} />
          </button>
        )}
      </header>

      <div className="gita-log" ref={logRef} role="log" aria-live="polite" aria-relevant="additions">
        {messages.map((message) => (
          <GitaMessage key={message.id} message={message} state={state} onAction={handleAction} onLogin={openLogin} />
        ))}
      </div>

      <div className="gita-topics" role="group" aria-label="Suggested questions">
        {QUICK_TOPICS.map((topic) => (
          <button key={topic.intent} type="button" onClick={() => ask(topic.label, topic.intent)}>{topic.label}</button>
        ))}
      </div>

      <form className="gita-input" onSubmit={submit}>
        <label className="gita-sr" htmlFor={`gita-input-${variant}`}>Ask GITA a question</label>
        <input
          id={`gita-input-${variant}`}
          ref={inputRef}
          value={draft}
          maxLength={200}
          onChange={(event) => setDraft(event.target.value)}
          placeholder="Ask about hackathons, courses, login…"
          autoComplete="off"
        />
        <button type="submit" aria-label="Send" disabled={!draft.trim()}><SendHorizontal size={18} /></button>
      </form>
    </section>
  )
}

// Floating "Ask GITA" button, shown once the inline guide has scrolled out of view.
export function GitaLauncher({ onLogin, watch = '.gita-inline', hidden = false }) {
  const [inlineVisible, setInlineVisible] = useState(true)
  const [open, setOpen] = useState(false)
  const reduce = useReducedMotion()

  useEffect(() => {
    const target = document.querySelector(watch)
    if (!target || typeof IntersectionObserver === 'undefined') { setInlineVisible(false); return undefined }
    const observer = new IntersectionObserver(([entry]) => setInlineVisible(entry.isIntersecting), { threshold: 0.1 })
    observer.observe(target)
    return () => observer.disconnect()
  }, [watch])

  useEffect(() => {
    if (!open) return undefined
    const onKey = (event) => { if (event.key === 'Escape') setOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  useEffect(() => { if (inlineVisible) setOpen(false) }, [inlineVisible])

  const show = !hidden && !inlineVisible
  return (
    <AnimatePresence>
      {show && !open && (
        <motion.button
          key="launcher"
          type="button"
          className="gita-launcher"
          onClick={() => setOpen(true)}
          aria-label="Ask GITA, the SLTC guide"
          initial={reduce ? false : { opacity: 0, y: 24, scale: 0.9 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={reduce ? { opacity: 0 } : { opacity: 0, y: 24, scale: 0.9 }}
          transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
        >
          <span className="gita-launcher-bot" aria-hidden="true"><GitaRobot title="" /></span>
          <span className="gita-launcher-label">Ask GITA</span>
        </motion.button>
      )}
      {show && open && (
        <motion.div
          key="panel"
          className="gita-panel"
          role="dialog"
          aria-label="GITA, the SLTC guide"
          initial={reduce ? false : { opacity: 0, y: 24, scale: 0.96 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={reduce ? { opacity: 0 } : { opacity: 0, y: 24, scale: 0.96 }}
          transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
        >
          <GitaChat variant="floating" onLogin={onLogin} onClose={() => setOpen(false)} />
        </motion.div>
      )}
    </AnimatePresence>
  )
}
