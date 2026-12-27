import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { BellRing, BellOff, X } from 'lucide-react'
import '../../notifications.css'
import { portalApi } from '../../lib/portalApi.js'
import {
  INBOX_REFRESH, MOOD_STYLES, TOAST_EVENT, currentSubscription, disablePush, enablePush, moodOf, pushSupport,
  registerWorker, sendTestPush, syncSubscription, tabFromUrl, toastKey,
} from '../../lib/push.js'

const DISMISS_KEY = 'sltc-push-prompt-later'
const CHANGED = 'sltc-push-changed'

// Shared on/off state for the prompt and the settings in the bell menu.
function usePushState() {
  const support = useMemo(() => pushSupport(), [])
  const [state, setState] = useState({ ready: false, on: false, permission: support.supported ? Notification.permission : 'unsupported' })
  const refresh = useCallback(async () => {
    if (!support.supported) return setState({ ready: true, on: false, permission: 'unsupported' })
    try {
      const subscription = await currentSubscription()
      setState({ ready: true, on: Boolean(subscription) && Notification.permission === 'granted', permission: Notification.permission })
    } catch {
      setState({ ready: true, on: false, permission: Notification.permission })
    }
  }, [support.supported])
  useEffect(() => {
    refresh()
    window.addEventListener(CHANGED, refresh)
    return () => window.removeEventListener(CHANGED, refresh)
  }, [refresh])
  return { support, ...state, refresh }
}

function announceChange() {
  window.dispatchEvent(new Event(CHANGED))
}

/* ------------------------------------------------------------- the prompt */

export function PushPrompt() {
  const push = usePushState()
  const reduceMotion = useReducedMotion()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [later, setLater] = useState(() => {
    try { return Number(localStorage.getItem(DISMISS_KEY) || 0) > Date.now() } catch { return false }
  })
  const [celebrate, setCelebrate] = useState(false)

  if (!push.ready || later) return null
  if (push.support.reason === 'ios-install') {
    return (
      <div className="push-prompt is-hint">
        <span className="push-prompt-bell" aria-hidden="true">📲</span>
        <div><strong>Want SLTC alerts on your iPhone?</strong><p>Tap <b>Share</b> → <b>Add to Home Screen</b>, open SLTC from your home screen, then turn on alerts here.</p></div>
        <button type="button" className="push-close" aria-label="Hide" onClick={() => remindLater(setLater)}><X size={15} /></button>
      </div>
    )
  }
  if (!push.support.supported || push.permission === 'denied' || (push.on && !celebrate)) return null

  async function turnOn() {
    setBusy(true)
    setError('')
    try {
      await enablePush()
      setCelebrate(true)
      announceChange()
      setTimeout(() => setCelebrate(false), 4200)
    } catch (enableError) {
      setError(enableError.message || 'Alerts could not be turned on.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AnimatePresence>
      <motion.div
        className={`push-prompt${celebrate ? ' is-done' : ''}`}
        initial={reduceMotion ? false : { opacity: 0, y: -12, scale: .98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: -8 }}
      >
        {celebrate ? (
          <>
            <span className="push-prompt-bell" aria-hidden="true">🥳</span>
            <div><strong>You're in the loop!</strong><p>Pop-up alerts are on for this device. Try one from the 🔔 menu at the top.</p></div>
            {!reduceMotion && <Confetti />}
          </>
        ) : (
          <>
            <span className={`push-prompt-bell${reduceMotion ? '' : ' wiggle'}`} aria-hidden="true">🔔</span>
            <div>
              <strong>Never miss a beat!</strong>
              <p>Get pop-up alerts for updates, deadlines, registrations and results on this phone or laptop, even when SLTC isn't open.</p>
              {error && <p className="push-error" role="alert">{error}</p>}
            </div>
            <div className="push-prompt-actions">
              <button type="button" className="portal-primary-button" disabled={busy} onClick={turnOn}><BellRing size={15} /> {busy ? 'Turning on…' : 'Turn on alerts'}</button>
              <button type="button" className="push-later" onClick={() => remindLater(setLater)}>Maybe later</button>
            </div>
          </>
        )}
      </motion.div>
    </AnimatePresence>
  )
}

function remindLater(setLater) {
  try { localStorage.setItem(DISMISS_KEY, String(Date.now() + 7 * 24 * 60 * 60 * 1000)) } catch { /* storage unavailable */ }
  setLater(true)
}

/* ------------------------------------------------- settings in the bell menu */

const TRY_MOODS = [['urgent', '🚨 Urgent'], ['celebrate', '🎉 Celebrate'], ['info', '📣 Update'], ['heads_up', '💛 Heads-up']]

export function PushSettings() {
  const push = usePushState()
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState('')

  async function run(key, action, success) {
    setBusy(key)
    setMessage('')
    try {
      await action()
      setMessage(success)
      announceChange()
    } catch (actionError) {
      setMessage(actionError.message || 'Something went wrong.')
    } finally {
      setBusy('')
    }
  }

  let status
  if (!push.ready) status = 'Checking…'
  else if (push.support.reason === 'insecure') status = 'Pop-up alerts need a secure (https) address.'
  else if (push.support.reason === 'ios-install') status = 'On iPhone: Share → Add to Home Screen first.'
  else if (!push.support.supported) status = 'This browser does not support pop-up alerts.'
  else if (push.permission === 'denied') status = 'Blocked in browser settings (lock icon → Notifications → Allow).'
  else status = push.on ? 'On for this device ✅' : 'Off for this device'

  return (
    <div className="push-settings">
      <div className="push-settings-head"><strong>Pop-up alerts</strong><small>{status}</small></div>
      {push.support.supported && push.permission !== 'denied' && (
        push.on ? (
          <>
            <span className="push-settings-label">Try one:</span>
            <div className="push-try">
              {TRY_MOODS.map(([mood, label]) => (
                <button key={mood} type="button" disabled={Boolean(busy)} onClick={() => run(mood, () => sendTestPush(mood), 'Sent! Look out for it 👀')}>{label}</button>
              ))}
            </div>
            <button type="button" className="push-toggle" disabled={Boolean(busy)} onClick={() => run('off', disablePush, 'Alerts turned off for this device.')}><BellOff size={13} /> Turn off</button>
          </>
        ) : (
          <button type="button" className="push-toggle is-on" disabled={Boolean(busy)} onClick={() => run('on', enablePush, 'Alerts are on 🎉')}><BellRing size={13} /> {busy === 'on' ? 'Turning on…' : 'Turn on alerts'}</button>
        )
      )}
      {message && <small className="push-settings-message">{message}</small>}
    </div>
  )
}

/* -------------------------------------------- in-app toasts while the portal is open */

export function PushToasts({ onOpenTab }) {
  const reduceMotion = useReducedMotion()
  const [toasts, setToasts] = useState([])
  const recent = useRef(new Map())

  const dismiss = useCallback((id) => setToasts((current) => current.filter((toast) => toast.id !== id)), [])

  const add = useCallback((payload) => {
    // The same notification can arrive by push and by the live inbox: show it once.
    const key = toastKey(payload)
    const now = Date.now()
    for (const [seenKey, at] of recent.current) if (now - at > 180000) recent.current.delete(seenKey)
    if (recent.current.has(key)) return
    recent.current.set(key, now)
    const id = `${now}-${Math.random().toString(36).slice(2, 7)}`
    const mood = moodOf(payload)
    setToasts((current) => [...current.slice(-2), { id, mood, payload }])
    if (navigator.vibrate && payload.vibrate && !reduceMotion) {
      try { navigator.vibrate(payload.vibrate) } catch { /* not allowed without a tap */ }
    }
    const stay = MOOD_STYLES[mood].stay
    if (stay) setTimeout(() => dismiss(id), stay)
  }, [dismiss, reduceMotion])

  useEffect(() => {
    const onToast = (event) => add(event.detail || {})
    window.addEventListener(TOAST_EVENT, onToast)
    if (!pushSupport().supported) return () => window.removeEventListener(TOAST_EVENT, onToast)
    // Keep the worker registered and this device linked to whoever is signed in.
    registerWorker().then(() => syncSubscription()).catch(() => {})
    const onMessage = (event) => {
      const data = event.data || {}
      if (data.type === 'sltc-push') {
        add(data.payload || {})
        window.dispatchEvent(new Event(INBOX_REFRESH))
      } else if (data.type === 'sltc-open') {
        const tab = tabFromUrl(data.url)
        if (tab) onOpenTab?.(tab)
      }
    }
    navigator.serviceWorker.addEventListener('message', onMessage)
    return () => {
      window.removeEventListener(TOAST_EVENT, onToast)
      navigator.serviceWorker.removeEventListener('message', onMessage)
    }
  }, [add, onOpenTab])

  const open = (id, payload) => {
    const tab = tabFromUrl(payload.url)
    if (tab) onOpenTab?.(tab)
    if (payload.nid) {
      portalApi('/api/notifications/read/', { method: 'POST', body: JSON.stringify({ ids: [payload.nid] }) })
        .then(() => window.dispatchEvent(new Event(INBOX_REFRESH))).catch(() => {})
    }
    dismiss(id)
  }

  const entrance = {
    urgent: { initial: { opacity: 0, scale: .7 }, animate: { opacity: 1, scale: 1, x: [0, -10, 10, -8, 8, -4, 4, 0] } },
    celebrate: { initial: { opacity: 0, y: 40, scale: .6, rotate: -6 }, animate: { opacity: 1, y: 0, scale: 1, rotate: 0 } },
    heads_up: { initial: { opacity: 0, y: 12 }, animate: { opacity: 1, y: 0 } },
    info: { initial: { opacity: 0, x: 80 }, animate: { opacity: 1, x: 0 } },
    gentle: { initial: { opacity: 0 }, animate: { opacity: 1 } },
  }

  return (
    <div className="push-toasts" aria-live="polite">
      <AnimatePresence>
        {toasts.map(({ id, mood, payload }) => (
          <motion.div
            key={id}
            layout
            className={`push-toast mood-${mood}`}
            role={mood === 'urgent' ? 'alert' : 'status'}
            initial={reduceMotion ? false : entrance[mood].initial}
            animate={reduceMotion ? { opacity: 1 } : entrance[mood].animate}
            exit={{ opacity: 0, x: 60, transition: { duration: .2 } }}
            transition={{ type: 'spring', stiffness: 380, damping: 22, duration: .6 }}
          >
            {mood === 'celebrate' && !reduceMotion && <Confetti />}
            <span className="push-toast-emoji" aria-hidden="true">{payload.emoji || '🔔'}</span>
            <button type="button" className="push-toast-body" onClick={() => open(id, payload)}>
              <small>{MOOD_STYLES[mood].label}</small>
              <strong>{payload.heading || (payload.title || '').replace(/^\S+\s/, '') || 'SLTC update'}</strong>
              {payload.message && <span>{payload.message}</span>}
              {payload.line && <em>{payload.line}</em>}
            </button>
            <button type="button" className="push-close" aria-label="Dismiss" onClick={() => dismiss(id)}><X size={14} /></button>
            {mood !== 'urgent' && !reduceMotion && <span className="push-toast-timer" style={{ animationDuration: `${MOOD_STYLES[mood].stay}ms` }} />}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}

function Confetti() {
  const pieces = useMemo(() => Array.from({ length: 22 }, (_, index) => ({
    id: index,
    x: Math.round((Math.random() - .5) * 320),
    y: Math.round(-60 - Math.random() * 120),
    r: Math.round(Math.random() * 540 - 270),
    color: ['#c99a35', '#eac66d', '#102a52', '#fffefa', '#2f6fd6'][index % 5],
    delay: Math.random() * .15,
  })), [])
  return (
    <span className="push-confetti" aria-hidden="true">
      {pieces.map((piece) => (
        <motion.i
          key={piece.id}
          style={{ background: piece.color }}
          initial={{ x: 0, y: 0, opacity: 1, rotate: 0 }}
          animate={{ x: piece.x, y: [0, piece.y, piece.y + 140], opacity: [1, 1, 0], rotate: piece.r }}
          transition={{ duration: 1.6, delay: piece.delay, ease: 'easeOut' }}
        />
      ))}
    </span>
  )
}
