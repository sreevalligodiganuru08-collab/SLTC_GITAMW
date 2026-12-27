// Browser side of SLTC pop-up notifications (Web Push). See public/sw.js and
// backend/sltc_portal/push.py.
import { portalApi } from './portalApi.js'

export const PORTAL_TABS = ['overview', 'courses', 'bootcamps', 'hackathons', 'mentoring', 'activity', 'certificates', 'profile', 'announcements']

// How each mood looks in the in-app toast.
export const MOOD_STYLES = {
  urgent: { label: 'Urgent', stay: 0 },
  celebrate: { label: 'Yay!', stay: 9000 },
  heads_up: { label: 'Heads-up', stay: 8000 },
  info: { label: 'Update', stay: 7000 },
  gentle: { label: 'Hi there', stay: 5000 },
}

export function moodOf(payload) {
  return MOOD_STYLES[payload?.mood] ? payload.mood : 'gentle'
}

export function urlBase64ToUint8Array(value) {
  const padded = `${value}${'='.repeat((4 - (value.length % 4)) % 4)}`.replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(padded)
  const bytes = new Uint8Array(raw.length)
  for (let index = 0; index < raw.length; index += 1) bytes[index] = raw.charCodeAt(index)
  return bytes
}

// "/portal?open=hackathons" -> "hackathons" (only known tabs).
export function tabFromUrl(url) {
  try {
    const tab = new URL(url, 'http://sltc.local').searchParams.get('open')
    return PORTAL_TABS.includes(tab) ? tab : ''
  } catch {
    return ''
  }
}

export function pushSupport() {
  if (typeof window === 'undefined') return { supported: false, reason: 'unavailable' }
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    const ios = /iPad|iPhone|iPod/.test(navigator.userAgent)
    return { supported: false, reason: ios ? 'ios-install' : 'browser' }
  }
  if (!window.isSecureContext) return { supported: false, reason: 'insecure' }
  return { supported: true, reason: '' }
}

export async function registerWorker() {
  return navigator.serviceWorker.register('/sw.js', { scope: '/' })
}

export async function currentSubscription() {
  const registration = await navigator.serviceWorker.getRegistration('/')
  return registration ? registration.pushManager.getSubscription() : null
}

export async function enablePush() {
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') {
    throw new Error(permission === 'denied'
      ? 'Notifications are blocked for this site. Allow them in your browser settings (the lock icon next to the address).'
      : 'Notifications were not allowed.')
  }
  const registration = await registerWorker()
  await navigator.serviceWorker.ready
  const { public_key: publicKey } = await portalApi('/api/push/config/')
  let subscription = await registration.pushManager.getSubscription()
  if (!subscription) {
    subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(publicKey) })
  }
  return portalApi('/api/push/subscriptions/', { method: 'POST', body: JSON.stringify(subscription.toJSON()) })
}

export async function disablePush() {
  const subscription = await currentSubscription()
  if (!subscription) return
  await portalApi('/api/push/subscriptions/', { method: 'DELETE', body: JSON.stringify({ endpoint: subscription.endpoint }) })
  await subscription.unsubscribe()
}

// Re-send the subscription after sign-in, so a device follows whoever uses it.
// Calls made at the same moment share one request.
let syncing = null
export function syncSubscription() {
  if (!syncing) {
    syncing = (async () => {
      if (!pushSupport().supported || Notification.permission !== 'granted') return false
      const subscription = await currentSubscription()
      if (!subscription) return false
      await portalApi('/api/push/subscriptions/', { method: 'POST', body: JSON.stringify(subscription.toJSON()) })
      return true
    })().finally(() => { syncing = null })
  }
  return syncing
}

export function sendTestPush(mood) {
  return portalApi('/api/push/test/', { method: 'POST', body: JSON.stringify({ mood }) })
}

/* ------------------------------------------- live inbox and in-app toasts */

export const INBOX_REFRESH = 'sltc-inbox-refresh'
export const TOAST_EVENT = 'sltc-toast'

// Push and inbox can report the same notification; this key lets the toast show once.
export function toastKey(payload) {
  const heading = payload?.heading || String(payload?.title || '').replace(/^\S+\s/, '')
  return `${heading}|${String(payload?.message || '').slice(0, 100)}`
}

export function showToast(payload) {
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent(TOAST_EVENT, { detail: payload }))
}

// A notification from GET /api/notifications/ as a toast payload.
export function inboxToast(item) {
  return {
    nid: item.id,
    title: `${item.emoji || '🔔'} ${item.title}`,
    heading: item.title,
    message: item.message && item.message.length > 240 ? `${item.message.slice(0, 239)}…` : item.message,
    mood: item.mood,
    emoji: item.emoji,
    line: item.line,
    url: `/portal?open=${item.tab || 'overview'}`,
  }
}

export function timeAgo(value, now = Date.now()) {
  const then = new Date(value).getTime()
  if (Number.isNaN(then)) return ''
  const seconds = Math.max(0, Math.round((now - then) / 1000))
  if (seconds < 45) return 'just now'
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`
  if (seconds < 86400) return `${Math.round(seconds / 3600)} h ago`
  if (seconds < 7 * 86400) return `${Math.round(seconds / 86400)} d ago`
  return new Date(value).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
}
