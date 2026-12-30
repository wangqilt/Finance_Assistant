async function request(path, options = {}) {
  const response = await fetch(path, options)
  let data = {}
  try {
    data = await response.json()
  } catch {
    data = {}
  }
  if (!response.ok) {
    throw new Error(data.detail || `请求失败（${response.status}）`)
  }
  return data
}

function jsonRequest(path, method, body) {
  return request(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function getSettings() {
  return request('/api/settings')
}

export function switchProfile(profile) {
  return jsonRequest('/api/settings/profile', 'POST', { profile })
}

export function uploadImage(file) {
  const form = new FormData()
  form.append('file', file)
  return request('/api/uploads', { method: 'POST', body: form })
}

export function listSessions() {
  return request('/api/sessions')
}

export function createSession(title = '') {
  return jsonRequest('/api/sessions', 'POST', { title })
}

export function getMessages(sessionId) {
  return request(`/api/sessions/${sessionId}/messages`)
}

export function sendChat(sessionId, text, imageId = null) {
  return jsonRequest(`/api/sessions/${sessionId}/chat`, 'POST', {
    text,
    image_id: imageId,
  })
}

export function confirmAction(sessionId, actionId, record) {
  return jsonRequest(`/api/sessions/${sessionId}/confirm`, 'POST', {
    action_id: actionId,
    record,
  })
}

export function rejectAction(sessionId, actionId) {
  return jsonRequest(`/api/sessions/${sessionId}/reject`, 'POST', {
    action_id: actionId,
  })
}

export function generateHandoff(sessionId) {
  return request(`/api/sessions/${sessionId}/handoff`, { method: 'POST' })
}
