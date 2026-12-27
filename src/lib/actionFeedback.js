// Result messages (success or error) that portal screens print inline. ActionFeedback
// watches for them anywhere on the page and also pops them up, so the outcome of a
// click is seen even when the message is printed far from the button.

export const MESSAGE_SELECTOR = [
  '.portal-error', '.portal-success', '.portal-alert-error', '.portal-alert-success',
  '.ep-alert.error', '.ep-alert.success', '.ep-scan-result', '.attendance-scanner-error',
].join(', ')

const ERROR_CLASSES = ['portal-error', 'portal-alert-error', 'error', 'attendance-scanner-error']

export function toneOf(classList) {
  const classes = Array.from(classList || [])
  return classes.some((name) => ERROR_CLASSES.includes(name)) ? 'error' : 'success'
}

export function cleanText(text, max = 220) {
  const value = String(text || '').replace(/\s+/g, ' ').trim()
  return value.length > max ? `${value.slice(0, max - 1)}…` : value
}

// The visible message without its buttons (a dismiss "×" is not part of the message).
export function messageText(element) {
  const copy = element.cloneNode(true)
  copy.querySelectorAll('button, svg, [aria-hidden="true"]').forEach((node) => node.remove())
  return cleanText(copy.textContent)
}

const LINES = {
  success: ['Nailed it! ✨', 'Done and dusted 🙌', 'Smooth! 😎', "You're on a roll 🚀", 'High five! ✋'],
  error: ["Oops! Let's fix that 🛠️", 'Hmm, not quite 🤔', 'Almost there - one small thing 👇', 'Tiny hiccup! 🙈'],
}

// The same message always gets the same playful line.
export function lineFor(tone, text) {
  const options = LINES[tone] || LINES.success
  let hash = 0
  for (const char of String(text)) hash = (hash * 31 + char.charCodeAt(0)) >>> 0
  return options[hash % options.length]
}
