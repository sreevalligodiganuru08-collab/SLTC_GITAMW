function readCookie(name) {
  const entry = document.cookie
    .split('; ')
    .find((cookie) => cookie.startsWith(`${name}=`))
  return entry ? decodeURIComponent(entry.slice(name.length + 1)) : ''
}

async function ensureCsrfCookie() {
  let response
  try {
    response = await fetch('/api/auth/csrf/', { credentials: 'include' })
  } catch (error) {
    console.error('SLTC API connection failed during CSRF setup:', error)
    throw new Error('Cannot reach the SLTC server. Check that the backend is running and try again.')
  }
  if (!response.ok) {
    throw new Error('Unable to prepare a secure request. Please try again.')
  }
}

function getErrorMessage(data, fallback) {
  if (typeof data?.detail === 'string') return data.detail
  if (typeof data === 'object' && data !== null) {
    const messages = Object.values(data)
      .flatMap((value) => (Array.isArray(value) ? value : [value]))
      .filter((value) => typeof value === 'string')
    if (messages.length) {
      if (messages.some((message) => /invitation code/i.test(message))) {
        return 'Invalid invitation code. Please check your code and try again.'
      }
      return messages.join(' ')
    }
  }
  return fallback
}

// A failed button action (anything but a read) is announced, so the reason pops up every
// time, even when the same message is already printed on the page (see ActionFeedback).
export const ACTION_ERROR_EVENT = 'sltc-action-error'
const QUIET_PATHS = ['/api/push/', '/api/notifications/']

function announceActionError(method, path, message) {
  if (['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method)) return
  if (QUIET_PATHS.some((prefix) => String(path).startsWith(prefix))) return
  if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent(ACTION_ERROR_EVENT, { detail: { message } }))
}

export async function portalApi(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase()
  if (!['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method) && !readCookie('csrftoken')) {
    await ensureCsrfCookie()
  }

  const headers = new Headers(options.headers || {})
  if (options.body && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  const csrfToken = readCookie('csrftoken')
  if (csrfToken && !['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method)) {
    headers.set('X-CSRFToken', csrfToken)
  }

  let response
  try {
    response = await fetch(path, {
      ...options,
      method,
      headers,
      credentials: 'include',
    })
  } catch (error) {
    console.error(`SLTC API connection failed for ${method} ${path}:`, error)
    const message = 'Cannot reach the SLTC server. Check that the backend is running and try again.'
    announceActionError(method, path, message)
    throw new Error(message)
  }

  const contentType = response.headers.get('content-type') || ''
  const data = contentType.includes('application/json')
    ? await response.json()
    : null
  if (!response.ok) {
    const error = new Error(getErrorMessage(data, `Request failed (${response.status}).`))
    error.status = response.status
    error.data = data
    announceActionError(method, path, error.message)
    throw error
  }
  return data
}


// Like portalApi, for endpoints that answer with a file (certificate previews and PDFs).
export async function portalBlob(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase()
  const safe = ['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method)
  if (!safe && !readCookie('csrftoken')) await ensureCsrfCookie()
  const headers = new Headers(options.headers || {})
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const csrfToken = readCookie('csrftoken')
  if (csrfToken && !safe) headers.set('X-CSRFToken', csrfToken)
  let response
  try {
    response = await fetch(path, { ...options, method, headers, credentials: 'include' })
  } catch {
    throw new Error('Cannot reach the SLTC server. Check that the backend is running and try again.')
  }
  if (!response.ok) {
    const data = (response.headers.get('content-type') || '').includes('application/json') ? await response.json() : null
    const error = new Error(getErrorMessage(data, `Request failed (${response.status}).`))
    error.status = response.status
    throw error
  }
  return response.blob()
}
