import { useCallback, useEffect, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { CheckCircle2, CircleAlert, X } from 'lucide-react'
import '../../notifications.css'
import { MESSAGE_SELECTOR, cleanText, lineFor, toneOf } from '../../lib/actionFeedback.js'

const STAY = { success: 4500, error: 7000 }

// Pops up every success or error message a screen prints (register, save, publish,
// upload, sign in ...). The inline message stays where it is; tapping an error pop-up
// scrolls to it.
export function ActionFeedback() {
  const reduceMotion = useReducedMotion()
  const [items, setItems] = useState([])

  const dismiss = useCallback((id) => setItems((current) => current.filter((item) => item.id !== id)), [])

  useEffect(() => {
    const lastText = new WeakMap()
    const recent = new Map()
    let frame = 0

    const scan = () => {
      frame = 0
      const now = Date.now()
      // A message inside an open dialog wins over a copy of it on the page behind.
      const found = [...document.querySelectorAll(MESSAGE_SELECTOR)]
      const inDialog = (element) => Boolean(element.closest('[aria-modal="true"], [role="dialog"]'))
      found.sort((a, b) => Number(inDialog(b)) - Number(inDialog(a)))
      found.forEach((element) => {
        if (element.closest('.action-toasts, .push-toasts')) return
        const text = cleanText(element.innerText || element.textContent)
        const previous = lastText.get(element)
        lastText.set(element, text)
        if (!text || text === previous || !element.getClientRects().length) return
        const tone = toneOf(element.classList)
        const key = `${tone}|${text}`
        if (now - (recent.get(key) || 0) < 2500) return
        recent.set(key, now)
        const id = `${now}-${Math.random().toString(36).slice(2, 7)}`
        setItems((current) => [...current.slice(-2), { id, tone, text, line: lineFor(tone, text), target: new WeakRef(element) }])
        setTimeout(() => dismiss(id), STAY[tone])
      })
    }

    const observer = new MutationObserver(() => { if (!frame) frame = requestAnimationFrame(scan) })
    observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['class'] })
    scan()
    return () => { observer.disconnect(); if (frame) cancelAnimationFrame(frame) }
  }, [dismiss])

  const reveal = (item) => {
    const element = item.target.deref()
    if (element && element.isConnected) {
      element.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'center' })
      element.classList.remove('action-flash')
      void element.offsetWidth
      element.classList.add('action-flash')
    }
    dismiss(item.id)
  }

  return (
    <div className="action-toasts" aria-hidden="true">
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
            <button type="button" className="action-toast-close" tabIndex={-1} onClick={() => dismiss(item.id)}><X size={14} /></button>
            {!reduceMotion && <span className="action-toast-timer" style={{ animationDuration: `${STAY[item.tone]}ms` }} />}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}
