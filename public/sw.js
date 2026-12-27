/* SLTC pop-up notifications (Web Push).
 * Shows notifications even when the portal is closed. If the portal is open and
 * focused, the message goes to the page instead, which shows an animated toast. */

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { title: 'SLTC update', body: event.data ? event.data.text() : '' }
  }
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    const focused = windows.find((client) => client.focused && client.visibilityState === 'visible')
    if (focused) {
      focused.postMessage({ type: 'sltc-push', payload: data })
      return
    }
    await self.registration.showNotification(data.title || 'SLTC update', {
      body: data.body || '',
      icon: data.icon || '/assets/sltc-notification-icon.png',
      badge: data.badge || '/assets/sltc-symbol.png',
      tag: data.tag,
      renotify: Boolean(data.tag),
      vibrate: data.vibrate || [120],
      requireInteraction: Boolean(data.requireInteraction),
      actions: (data.actions || []).slice(0, 2),
      timestamp: data.timestamp || Date.now(),
      data: { url: data.url || '/portal', mood: data.mood },
    })
  })())
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  if (event.action === 'dismiss') return
  const url = new URL((event.notification.data && event.notification.data.url) || '/portal', self.location.origin)
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    const portal = windows.find((client) => new URL(client.url).origin === url.origin)
    if (portal) {
      await portal.focus()
      portal.postMessage({ type: 'sltc-open', url: url.pathname + url.search })
      return
    }
    await self.clients.openWindow(url.href)
  })())
})
