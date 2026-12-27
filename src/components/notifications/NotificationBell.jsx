import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion'
import { Bell, CheckCheck } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { INBOX_REFRESH, inboxToast, showToast, timeAgo } from '../../lib/push.js'
import { PushSettings } from './PushCenter.jsx'

const POLL_MS = 15000

// The signed-in user's notifications, kept live: refreshed every 15 s while the page is
// visible, at once when a pop-up push arrives, and whenever the window regains focus.
// Anything new also pops up as an in-app toast, so people without device alerts still
// see updates in real time.
export function useInbox() {
  const [inbox, setInbox] = useState({ unread: 0, items: [], loaded: false })
  const lastSeen = useRef(null)

  const load = useCallback(async () => {
    try {
      const data = await portalApi('/api/notifications/')
      const items = Array.isArray(data.items) ? data.items : []
      if (lastSeen.current !== null) {
        items.filter((item) => item.id > lastSeen.current && !item.is_read).slice(0, 3).reverse()
          .forEach((item) => showToast(inboxToast(item)))
      }
      lastSeen.current = Math.max(lastSeen.current || 0, data.latest_id || 0)
      setInbox({ unread: data.unread || 0, items, loaded: true })
    } catch { /* offline or signed out: keep what we have */ }
  }, [])

  useEffect(() => {
    load()
    const timer = setInterval(() => { if (document.visibilityState === 'visible') load() }, POLL_MS)
    const onVisible = () => { if (document.visibilityState === 'visible') load() }
    window.addEventListener(INBOX_REFRESH, load)
    window.addEventListener('focus', load)
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      clearInterval(timer)
      window.removeEventListener(INBOX_REFRESH, load)
      window.removeEventListener('focus', load)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [load])

  const markRead = useCallback(async (ids) => {
    setInbox((current) => {
      const target = ids ? new Set(ids) : null
      let cleared = 0
      const items = current.items.map((item) => {
        if (!item.is_read && (!target || target.has(item.id))) { cleared += 1; return { ...item, is_read: true } }
        return item
      })
      return { ...current, items, unread: ids ? Math.max(0, current.unread - cleared) : 0 }
    })
    try {
      const result = await portalApi('/api/notifications/read/', { method: 'POST', body: JSON.stringify(ids ? { ids } : {}) })
      setInbox((current) => ({ ...current, unread: result.unread ?? current.unread }))
    } catch { load() }
  }, [load])

  return { ...inbox, reload: load, markRead }
}

export function NotificationBell({ onOpenTab }) {
  const reduceMotion = useReducedMotion()
  const inbox = useInbox()
  const [open, setOpen] = useState(false)
  const [filter, setFilter] = useState('all')
  const wrap = useRef(null)
  const previousUnread = useRef(0)
  const [ring, setRing] = useState(false)

  // A little ring whenever something new arrives.
  useEffect(() => {
    if (inbox.unread > previousUnread.current && inbox.loaded && !reduceMotion) {
      setRing(true)
      const timer = setTimeout(() => setRing(false), 1200)
      previousUnread.current = inbox.unread
      return () => clearTimeout(timer)
    }
    previousUnread.current = inbox.unread
    return undefined
  }, [inbox.unread, inbox.loaded, reduceMotion])

  // While the panel is open, pop-ups move to the bottom so they never cover it.
  useEffect(() => {
    document.documentElement.toggleAttribute('data-sltc-bell-open', open)
    return () => document.documentElement.removeAttribute('data-sltc-bell-open')
  }, [open])

  useEffect(() => {
    if (!open) return undefined
    const onDown = (event) => { if (wrap.current && !wrap.current.contains(event.target)) setOpen(false) }
    const onKey = (event) => { if (event.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open])

  const items = filter === 'unread' ? inbox.items.filter((item) => !item.is_read) : inbox.items
  const choose = (item) => {
    if (!item.is_read) inbox.markRead([item.id])
    onOpenTab?.(item.tab)
    setOpen(false)
  }

  return (
    <div className="portal-notification-wrap notif-wrap" ref={wrap}>
      <button
        type="button"
        className={`portal-icon-button portal-notification-button${ring ? ' notif-ring' : ''}`}
        onClick={() => { setOpen((value) => !value); if (!open) inbox.reload() }}
        aria-label={inbox.unread ? `Notifications, ${inbox.unread} unread` : 'Notifications'}
        aria-expanded={open}
      >
        <Bell size={17} />
        <AnimatePresence>
          {inbox.unread > 0 && (
            <motion.span
              key={inbox.unread}
              className="notif-badge"
              initial={reduceMotion ? false : { scale: 0 }}
              animate={{ scale: 1 }}
              exit={{ scale: 0 }}
              transition={{ type: 'spring', stiffness: 500, damping: 14 }}
            >{inbox.unread > 9 ? '9+' : inbox.unread}</motion.span>
          )}
        </AnimatePresence>
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            className="portal-notification-popover notif-popover"
            initial={reduceMotion ? false : { opacity: 0, y: 7, scale: .98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reduceMotion ? undefined : { opacity: 0, y: 5 }}
          >
            <div className="notif-head">
              <div><strong>Notifications</strong><small>{inbox.unread ? `${inbox.unread} new` : 'All caught up'}</small></div>
              {inbox.unread > 0 && <button type="button" className="notif-markall" onClick={() => inbox.markRead(null)}><CheckCheck size={14} /> Mark all read</button>}
            </div>
            <div className="notif-filter" role="tablist" aria-label="Show">
              {[['all', 'All'], ['unread', 'Unread']].map(([id, label]) => (
                <button key={id} type="button" role="tab" aria-selected={filter === id} className={filter === id ? 'active' : ''} onClick={() => setFilter(id)}>{label}</button>
              ))}
            </div>
            <div className="notif-list">
              {items.length ? items.map((item, index) => (
                <motion.button
                  type="button"
                  key={item.id}
                  className={`notif-item mood-${item.mood}${item.is_read ? '' : ' is-unread'}`}
                  onClick={() => choose(item)}
                  initial={reduceMotion ? false : { opacity: 0, x: 14 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: Math.min(index, 8) * .03 }}
                >
                  <span className="notif-emoji" aria-hidden="true">{item.emoji}</span>
                  <span className="notif-text">
                    <strong>{item.title}</strong>
                    <span>{item.message}</span>
                    <small>{timeAgo(item.created_at)}</small>
                  </span>
                  {!item.is_read && <i className="notif-unread-dot" aria-label="Unread" />}
                </motion.button>
              )) : (
                <div className="notif-empty"><span aria-hidden="true">✨</span><strong>{filter === 'unread' ? 'No unread notifications' : 'Nothing here yet'}</strong><p>Updates, registrations, results and announcements will show up here as they happen.</p></div>
              )}
            </div>
            <PushSettings />
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
