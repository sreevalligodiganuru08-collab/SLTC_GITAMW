// Signature options under "Customize certificate", shared by the hackathon,
// bootcamp and course certificate studios. Mirrors
// backend/sltc_portal/certificate_signatories.py.

export const SIGNATORY_ROLES = {
  community_lead: { label: 'Community Lead', hint: 'SLTC community lead' },
  community_member: { label: 'Community Member', hint: 'SLTC community member' },
  hod: { label: 'HOD', title: 'Head of the Department', hint: 'Needs the department name' },
  faculty_coordinator: { label: 'Faculty Coordinator', hint: 'Faculty in charge of the event' },
  principal: { label: 'Principal', hint: 'College principal' },
  course_instructor: { label: 'Course Instructor', hint: 'Instructor of this course' },
}

export const EVENT_SIGNATORY_ROLES = ['community_lead', 'community_member', 'hod', 'faculty_coordinator', 'principal']
export const COURSE_SIGNATORY_ROLES = ['course_instructor', ...EVENT_SIGNATORY_ROLES]
export const MAX_SIGNATORIES = 5

export function blankSignatory(role, name = '') {
  return { role, name, department: '', signature_data: '' }
}

export function defaultSignatories(roles = EVENT_SIGNATORY_ROLES, names = {}) {
  const first = roles.includes('course_instructor') ? ['course_instructor', 'community_lead'] : ['community_lead', 'community_member']
  return first.map((role) => blankSignatory(role, names[role] || ''))
}

export function designationFor(role, department = '') {
  if (role === 'hod') return department.trim() ? `Head of the Department, ${department.trim()}` : 'Head of the Department'
  return SIGNATORY_ROLES[role]?.label || role
}

// Turning a role on or off keeps the list in the order the roles are offered.
export function toggleSignatory(list, role, roles = EVENT_SIGNATORY_ROLES) {
  if (list.some((item) => item.role === role)) return list.filter((item) => item.role !== role)
  if (list.length >= MAX_SIGNATORIES) return list
  return [...list, blankSignatory(role)].sort((a, b) => roles.indexOf(a.role) - roles.indexOf(b.role))
}

export function updateSignatory(list, role, changes) {
  return list.map((item) => (item.role === role ? { ...item, ...changes } : item))
}

export function signatoryProblem(list) {
  if (!list.length) return 'Choose at least one signature for the certificate.'
  if (list.length > MAX_SIGNATORIES) return `A certificate can carry at most ${MAX_SIGNATORIES} signatures.`
  const hod = list.find((item) => item.role === 'hod')
  if (hod && !hod.department.trim()) return 'Enter the department name for the HOD signature.'
  return ''
}

export function signatoriesPayload(list) {
  return list.map(({ role, name, department, signature_data: signature }) => ({
    role,
    name: name.trim(),
    department: role === 'hod' ? department.trim() : '',
    signature_data: signature || '',
  }))
}

// What the live preview prints for each chosen signature.
export function previewSignatories(list) {
  return list.map((item) => ({
    role: item.role,
    name: item.name.trim() || SIGNATORY_ROLES[item.role]?.label || item.role,
    designation: designationFor(item.role, item.department),
    signature_data: item.signature_data || '',
  }))
}
