// Download a file from an authenticated API endpoint (CSV exports and the like).
export async function downloadFromApi(path, fallbackName) {
  let response
  try {
    response = await fetch(path, { credentials: 'include' })
  } catch {
    throw new Error('Cannot reach the SLTC server. Check that the backend is running and try again.')
  }
  if (!response.ok) {
    let detail = ''
    try {
      detail = (await response.json())?.detail || ''
    } catch {
      // Not JSON.
    }
    throw new Error(detail || `The download failed (${response.status}).`)
  }
  const blob = await response.blob()
  const disposition = response.headers.get('content-disposition') || ''
  const filename = /filename="([^"]+)"/.exec(disposition)?.[1] || fallbackName
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
