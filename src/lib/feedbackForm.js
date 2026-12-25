// Framework-free helpers for the dynamic feedback forms shared by Courses, Bootcamps and
// Hackathons. Unit-tested with `npm test`; the backend re-validates every answer.

export const QUESTION_TYPES = [
  ['short_answer', 'Short text'],
  ['long_answer', 'Long text'],
  ['single_choice', 'Single choice'],
  ['multiple_choice', 'Multiple choice'],
  ['dropdown', 'Dropdown'],
  ['rating', 'Star rating (1–5)'],
  ['yes_no', 'Yes / No'],
  ['emoji_rating', 'Emoji rating'],
]

export const CHOICE_TYPES = ['single_choice', 'multiple_choice', 'dropdown']
export const MAX_QUESTIONS = 50

export function questionOptions(question) {
  if (Array.isArray(question?.options)) return question.options
  if (typeof question?.options === 'string') {
    try {
      const parsed = JSON.parse(question.options)
      return Array.isArray(parsed) ? parsed : []
    } catch {
      return []
    }
  }
  return []
}

export function blankQuestion() {
  return { text: '', answer_type: 'short_answer', options: [], is_required: false }
}

export function moveItem(list, from, to) {
  if (to < 0 || to >= list.length || from === to) return list
  const next = [...list]
  const [item] = next.splice(from, 1)
  next.splice(to, 0, item)
  return next
}

// Returns '' when the builder draft can be saved, otherwise the first problem found.
export function builderProblem(form) {
  if (!form?.title?.trim()) return 'Give the form a title.'
  const questions = form.questions || []
  if (!questions.length) return 'Add at least one question.'
  if (questions.length > MAX_QUESTIONS) return `A form can have up to ${MAX_QUESTIONS} questions.`
  for (let index = 0; index < questions.length; index += 1) {
    const question = questions[index]
    if (!question.text?.trim()) return `Question ${index + 1} needs text.`
    if (CHOICE_TYPES.includes(question.answer_type)) {
      const options = questionOptions(question).map((option) => String(option).trim()).filter(Boolean)
      const unique = new Set(options.map((option) => option.toLowerCase()))
      if (options.length < 2 || unique.size !== options.length) return `Question ${index + 1} needs at least two different options.`
    }
  }
  return ''
}

export function savePayload(form) {
  return {
    title: form.title.trim(),
    welcome_message: form.welcome_message || '',
    allow_resubmission: Boolean(form.allow_resubmission),
    questions: (form.questions || []).map((question) => ({
      ...(question.id ? { id: question.id } : {}),
      text: question.text.trim(),
      answer_type: question.answer_type,
      options: CHOICE_TYPES.includes(question.answer_type)
        ? questionOptions(question).map((option) => String(option).trim()).filter(Boolean)
        : [],
      is_required: Boolean(question.is_required),
    })),
  }
}

export function isAnswered(value) {
  if (value === null || value === undefined) return false
  if (typeof value === 'string') return value.trim() !== ''
  if (Array.isArray(value)) return value.length > 0
  return true
}

// Question numbers (1-based) of required questions without an answer.
export function missingRequired(questions, draft) {
  return (questions || [])
    .map((question, index) => (question.is_required && !isAnswered(draft[question.id]) ? index + 1 : null))
    .filter(Boolean)
}

export function submissionPayload(questions, draft) {
  return {
    answers: (questions || []).map((question) => {
      const value = draft[question.id]
      if (!isAnswered(value)) return { question_id: question.id, value: question.answer_type === 'multiple_choice' ? [] : null }
      return { question_id: question.id, value: typeof value === 'string' ? value.trim() : value }
    }),
  }
}

// Earlier answers (from the server) as a draft, for editing when resubmission is allowed.
export function draftFromAnswers(rows) {
  const draft = {}
  for (const row of rows || []) {
    if (row.question_id) draft[row.question_id] = row.value
  }
  return draft
}

export function formatAnswer(value) {
  if (value === null || value === undefined || value === '' || (Array.isArray(value) && !value.length)) return 'No answer'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (Array.isArray(value)) return value.join(', ')
  return String(value)
}
