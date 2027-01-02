async function request(path, options = {}) {
  const { method = 'GET', body, headers = {}, raw = false } = options
  const finalHeaders = { 'X-Requested-With': 'finance-assistant', ...headers }
  const init = { method, headers: finalHeaders }
  if (body !== undefined) {
    if (body instanceof FormData) {
      init.body = body
    } else {
      if (!finalHeaders['Content-Type']) {
        finalHeaders['Content-Type'] = 'application/json'
      }
      init.body = typeof body === 'string' ? body : JSON.stringify(body)
    }
  }

  const response = await fetch(path, init)
  if (raw) {
    if (!response.ok) {
      throw new Error(`请求失败（${response.status}）`)
    }
    return response.text()
  }

  let data
  try {
    data = await response.json()
  } catch (err) {
    throw new Error(`服务未返回有效 JSON（${response.status}）`, { cause: err })
  }
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((item) => item.msg).join('；') : data.detail
    throw new Error(detail || `请求失败（${response.status}）`)
  }
  return data
}

function jsonRequest(path, method, body) {
  return request(path, { method, body })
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

export function resumeSession(sessionId) {
  return request(`/api/sessions/${sessionId}/resume`, { method: 'POST' })
}

export function generateHandoff(sessionId) {
  return request(`/api/sessions/${sessionId}/handoff`, { method: 'POST' })
}

export function getMobileLink(ip) {
  const query = ip ? `?ip=${encodeURIComponent(ip)}` : ''
  return request(`/api/mobile/link${query}`)
}

export function rotateMobileToken() {
  return request('/api/mobile/token/rotate', { method: 'POST' })
}

export function listInbox() {
  return request('/api/inbox')
}

export function getInboxItem(id) {
  return request(`/api/inbox/${id}`)
}

export function confirmInboxItem(id, record) {
  return jsonRequest(`/api/inbox/${id}/confirm`, 'POST', { record })
}

export function rejectInboxItem(id) {
  return request(`/api/inbox/${id}/reject`, { method: 'POST' })
}

export function retryInboxItem(id) {
  return request(`/api/inbox/${id}/retry`, { method: 'POST' })
}

export function inboxImageUrl(imageId) {
  return `/api/images/${imageId}`
}
