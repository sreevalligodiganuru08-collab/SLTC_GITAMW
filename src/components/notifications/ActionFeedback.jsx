import { useCallback, useEffect, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { CheckCircle2, CircleAlert, X } from 'lucide-react'
import '../../notifications.css'
import { MESSAGE_SELECTOR, cleanText, lineFor, messageText, toneOf } from '../../lib/actionFeedback.js'
import { ACTION_ERROR_EVENT } from '../../lib/portalApi.js'

// Errors stay until closed with the cross; successes fade on their own.
const STAY = { success: 4500, error: 0 }

// Pops up every success or error message a screen prints (register, save, publish,
// upload, sign in ...), and every failed action reported by portalApi, even when the
// same message is already on the page. Tapping an error scrolls to its inline message.
export function ActionFeedback() {
  const reduceMotion = useReducedMotion()
  const [items, setItems] = useState([])

  const dismiss = useCallback((id) => setItems((current) => current.filter((item) => item.id !== id)), [])

  const add = useCallback((tone, text, element) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
    // The same message again: replay it (shake / bounce) instead of stacking a copy.
    setItems((current) => [
      ...current.filter((item) => !(item.tone === tone && item.text === text)).slice(-2),
      { id, tone, text, line: lineFor(tone, text), target: element ? new WeakRef(element) : null },
    ])
    if (STAY[tone]) setTimeout(() => dismiss(id), STAY[tone])
  }, [dismiss])

  useEffect(() => {
    const lastText = new WeakMap()
    const recent = new Map()
    let frame = 0
    const fresh = (tone, text) => {
      const key = `${tone}|${text}`
      const now = Date.now()
      if (now - (recent.get(key) || 0) < 1500) return false
      recent.set(key, now)
      return true
    }

    const scan = () => {
      frame = 0
      // A message inside an open dialog wins over a copy of it on the page behind.
      const found = [...document.querySelectorAll(MESSAGE_SELECTOR)]
      const inDialog = (element) => Boolean(element.closest('[aria-modal="true"], [role="dialog"]'))
      found.sort((a, b) => Number(inDialog(b)) - Number(inDialog(a)))
      found.forEach((element) => {
        if (element.closest('.action-toasts, .push-toasts')) return
        const text = messageText(element)
        const previous = lastText.get(element)
        lastText.set(element, text)
        if (!text || text === previous || !element.getClientRects().length) return
        const tone = toneOf(element.classList)
        if (fresh(tone, text)) add(tone, text, element)
        else {
          // Already popped up from the failed request: link it to this message for "jump to".
          setItems((current) => current.map((item) => (
            item.tone === tone && item.text === text && !item.target?.deref() ? { ...item, target: new WeakRef(element) } : item
          )))
        }
      })
    }
    const onActionError = (event) => {
      const text = cleanText(event.detail?.message)
      if (text && fresh('error', text)) add('error', text, null)
    }
    window.addEventListener(ACTION_ERROR_EVENT, onActionError)

    const observer = new MutationObserver(() => { if (!frame) frame = requestAnimationFrame(scan) })
    observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['class'] })
    scan()
    return () => {
      observer.disconnect()
      window.removeEventListener(ACTION_ERROR_EVENT, onActionError)
      if (frame) cancelAnimationFrame(frame)
    }
  }, [add])

  const reveal = (item) => {
    const element = item.target?.deref()
    if (element && element.isConnected) {
      element.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' })
      element.classList.remove('action-flash')
      void element.offsetWidth
      element.classList.add('action-flash')
    }
    dismiss(item.id)
  }

  return (
    <div className="action-toasts">
      <AnimatePresence>
        {items.map((item) => (
          <motion.div
            key={item.id}
            layout
            className={`action-toast is-${item.tone}`}
            initial={reduceMotion ? false : item.tone === 'error' ? { opacity: 0, y: 30, scale: .9 } : { opacity: 0, y: 30, scale: .7 }}
            animate={reduceMotion ? { opacity: 1 } : item.tone === 'error'
              ? { opacity: 1, y: 0, scale: 1, x: [0, -9, 9, -6, 6, -3, 0] }
              : { opacity: 1, y: 0, scale: [0.7, 1.06, 1] }}
            exit={{ opacity: 0, y: 16, scale: .95, transition: { duration: .18 } }}
            transition={{ duration: .5, ease: 'easeOut' }}
          >
            <span className="action-toast-icon">{item.tone === 'error' ? <CircleAlert size={20} /> : <CheckCircle2 size={20} />}</span>
            <button type="button" className="action-toast-body" tabIndex={-1} onClick={() => reveal(item)}>
              <strong>{item.line}</strong>
              <span>{item.text}</span>
            </button>
            <button type="button" className="action-toast-close" aria-label="Close" title="Close" onClick={() => dismiss(item.id)}><X size={16} /></button>
            {!reduceMotion && STAY[item.tone] > 0 && <span className="action-toast-timer" style={{ animationDuration: `${STAY[item.tone]}ms` }} />}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}
