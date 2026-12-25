import test from 'node:test'
import assert from 'node:assert/strict'
import {
  COURSE_SIGNATORY_ROLES, EVENT_SIGNATORY_ROLES, MAX_SIGNATORIES, defaultSignatories, designationFor,
  previewSignatories, signatoriesPayload, signatoryProblem, toggleSignatory, updateSignatory,
} from './certificateSignatories.js'

test('defaults keep the community signatures, courses lead with the instructor', () => {
  assert.deepEqual(defaultSignatories().map((item) => item.role), ['community_lead', 'community_member'])
  const course = defaultSignatories(COURSE_SIGNATORY_ROLES, { course_instructor: 'Ms. Rao' })
  assert.deepEqual(course.map((item) => [item.role, item.name]), [['course_instructor', 'Ms. Rao'], ['community_lead', '']])
})

test('toggling keeps offered order and the five-signature limit', () => {
  let list = defaultSignatories()
  list = toggleSignatory(list, 'principal')
  list = toggleSignatory(list, 'hod')
  assert.deepEqual(list.map((item) => item.role), ['community_lead', 'community_member', 'hod', 'principal'])
  list = toggleSignatory(list, 'community_member')
  assert.deepEqual(list.map((item) => item.role), ['community_lead', 'hod', 'principal'])
  let full = []
  for (const role of EVENT_SIGNATORY_ROLES) full = toggleSignatory(full, role)
  assert.equal(full.length, MAX_SIGNATORIES)
  assert.equal(toggleSignatory(full, 'course_instructor', COURSE_SIGNATORY_ROLES).length, MAX_SIGNATORIES)
})

test('HOD needs a department, and it shows in the designation', () => {
  let list = toggleSignatory([], 'hod')
  assert.match(signatoryProblem(list), /department/)
  list = updateSignatory(list, 'hod', { department: ' CSE ', name: 'Dr. K ' })
  assert.equal(signatoryProblem(list), '')
  assert.equal(designationFor('hod', 'CSE'), 'Head of the Department, CSE')
  assert.deepEqual(signatoriesPayload(list), [{ role: 'hod', name: 'Dr. K', department: 'CSE', signature_data: '' }])
  assert.equal(signatoryProblem([]), 'Choose at least one signature for the certificate.')
})

test('preview falls back to the role name when no printed name is given', () => {
  const [row] = previewSignatories([{ role: 'principal', name: '', department: '', signature_data: 'data:x' }])
  assert.deepEqual(row, { role: 'principal', name: 'Principal', designation: 'Principal', signature_data: 'data:x' })
})
