import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  builderProblem, draftFromAnswers, formatAnswer, missingRequired, moveItem, questionOptions, savePayload, submissionPayload,
} from './feedbackForm.js'

test('reads options stored as arrays or JSON text', () => {
  assert.deepEqual(questionOptions({ options: ['A', 'B'] }), ['A', 'B'])
  assert.deepEqual(questionOptions({ options: '["A","B"]' }), ['A', 'B'])
  assert.deepEqual(questionOptions({ options: 'not json' }), [])
  assert.deepEqual(questionOptions(null), [])
})

test('reorders questions without mutating the list', () => {
  const list = ['a', 'b', 'c']
  assert.deepEqual(moveItem(list, 0, 1), ['b', 'a', 'c'])
  assert.deepEqual(moveItem(list, 2, 0), ['c', 'a', 'b'])
  assert.equal(moveItem(list, 0, -1), list)
  assert.deepEqual(list, ['a', 'b', 'c'])
})

test('builder checks titles, question text and choice options', () => {
  const base = { title: 'Feedback', questions: [{ text: 'How was it?', answer_type: 'rating' }] }
  assert.equal(builderProblem(base), '')
  assert.match(builderProblem({ ...base, title: ' ' }), /title/)
  assert.match(builderProblem({ ...base, questions: [] }), /at least one/)
  assert.match(builderProblem({ ...base, questions: [{ text: '', answer_type: 'rating' }] }), /Question 1/)
  assert.match(builderProblem({ ...base, questions: [{ text: 'Pick', answer_type: 'dropdown', options: ['One', ' '] }] }), /two different/)
  assert.match(builderProblem({ ...base, questions: [{ text: 'Pick', answer_type: 'single_choice', options: ['Yes', 'yes'] }] }), /two different/)
})

test('save payload trims text and drops options from non-choice questions', () => {
  const payload = savePayload({
    title: ' Form ', allow_resubmission: 1,
    questions: [
      { id: 4, text: ' Track ', answer_type: 'dropdown', options: ['A ', '', 'B'], is_required: 1 },
      { text: 'Notes', answer_type: 'long_answer', options: ['stale'] },
    ],
  })
  assert.equal(payload.title, 'Form')
  assert.equal(payload.allow_resubmission, true)
  assert.deepEqual(payload.questions[0], { id: 4, text: 'Track', answer_type: 'dropdown', options: ['A', 'B'], is_required: true })
  assert.deepEqual(payload.questions[1].options, [])
  assert.equal('id' in payload.questions[1], false)
})

test('required answers and submission values', () => {
  const questions = [
    { id: 1, answer_type: 'short_answer', is_required: true },
    { id: 2, answer_type: 'multiple_choice', is_required: true },
    { id: 3, answer_type: 'yes_no', is_required: true },
    { id: 4, answer_type: 'rating', is_required: false },
  ]
  assert.deepEqual(missingRequired(questions, { 1: '  ', 2: [], 3: false }), [1, 2])
  assert.deepEqual(missingRequired(questions, { 1: 'ok', 2: ['x'], 3: false }), [])
  assert.deepEqual(submissionPayload(questions, { 1: ' hi ', 2: ['x'], 3: false }).answers, [
    { question_id: 1, value: 'hi' }, { question_id: 2, value: ['x'] }, { question_id: 3, value: false }, { question_id: 4, value: null },
  ])
  assert.deepEqual(draftFromAnswers([{ question_id: 1, value: 'hi' }, { question_id: null, value: 'old' }]), { 1: 'hi' })
  assert.equal(formatAnswer(true), 'Yes')
  assert.equal(formatAnswer(['a', 'b']), 'a, b')
  assert.equal(formatAnswer(null), 'No answer')
})
