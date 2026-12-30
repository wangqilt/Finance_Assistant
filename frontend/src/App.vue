<template>
  <div class="app">
    <header class="topbar">
      <strong>财务小助手</strong>
      <span v-if="settings" class="badge">
        {{ settings.profile }} · {{ settings.location }} · {{ settings.model }} · {{ settings.privacy_mode }}
      </span>
      <span v-if="error" class="error">{{ error }}</span>
    </header>

    <main class="layout">
      <aside class="sidebar">
        <button class="new-session" @click="createNewSession">+ 新建会话</button>
        <ul class="session-list">
          <li
            v-for="session in sessions"
            :key="session.id"
            :class="{ active: session.id === currentSessionId }"
            @click="selectSession(session.id)"
          >
            <div class="session-title">{{ session.title }}</div>
            <div class="session-meta">{{ session.profile }} · {{ session.updated_at }}</div>
          </li>
        </ul>
      </aside>

      <section class="center">
        <ChatPanel :messages="messages" @send="onSend" @handoff="onHandoff" />
        <pre v-if="handoff" class="handoff">{{ handoff }}</pre>
      </section>

      <aside class="right">
        <DropZone @uploaded="onUploaded" />
        <InvoiceConfirmCard
          :pending="pending"
          :message="confirmMessage"
          @confirm="onConfirm"
          @reject="onReject"
        />
        <MobileUploadPanel v-if="settings?.mobile_enabled" @open-item="openInboxItem" />
        <InvoiceConfirmCard
          :pending="inboxTarget"
          :message="inboxMessage"
          @confirm="confirmInbox"
          @reject="rejectInbox"
        />
        <SettingsPanel :settings="settings" @profile-changed="onProfileChanged" />
      </aside>
    </main>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import ChatPanel from './components/ChatPanel.vue'
import DropZone from './components/DropZone.vue'
import InvoiceConfirmCard from './components/InvoiceConfirmCard.vue'
import MobileUploadPanel from './components/MobileUploadPanel.vue'
import SettingsPanel from './components/SettingsPanel.vue'
import {
  confirmAction,
  confirmInboxItem,
  createSession,
  generateHandoff,
  getInboxItem,
  getMessages,
  getSettings,
  listSessions,
  rejectAction,
  rejectInboxItem,
  sendChat,
} from './api.js'

const settings = ref(null)
const sessions = ref([])
const currentSessionId = ref(null)
const messages = ref([])
const pending = ref(null)
const confirmMessage = ref('')
const inboxTarget = ref(null)
const inboxMessage = ref('')
const handoff = ref('')
const error = ref('')

onMounted(async () => {
  try {
    settings.value = await getSettings()
    await refreshSessions()
  } catch (err) {
    error.value = err.message
  }
})

function showError(err) {
  error.value = err?.message || String(err)
}

async function refreshSessions() {
  const data = await listSessions()
  sessions.value = data.sessions || []
  if (!currentSessionId.value && sessions.value.length > 0) {
    await selectSession(sessions.value[0].id)
  }
}

async function ensureSession() {
  if (currentSessionId.value) return currentSessionId.value
  const data = await createSession('')
  currentSessionId.value = data.session_id
  await refreshSessions()
  return currentSessionId.value
}

async function selectSession(sessionId) {
  error.value = ''
  currentSessionId.value = sessionId
  pending.value = null
  confirmMessage.value = ''
  const data = await getMessages(sessionId)
  messages.value = data.messages || []
}

async function createNewSession() {
  try {
    const data = await createSession('')
    currentSessionId.value = data.session_id
    messages.value = []
    pending.value = null
    await refreshSessions()
  } catch (err) {
    showError(err)
  }
}

async function loadMessages(sessionId) {
  const data = await getMessages(sessionId)
  messages.value = data.messages || []
}

async function sendText(text, imageId = null) {
  error.value = ''
  try {
    const sessionId = await ensureSession()
    const data = await sendChat(sessionId, text, imageId)
    pending.value = data.pending || null
    confirmMessage.value = ''
    await loadMessages(sessionId)
    await refreshSessions()
  } catch (err) {
    showError(err)
  }
}

function onSend(text) {
  sendText(text)
}

function onUploaded({ imageId }) {
  sendText('归档这张发票', imageId)
}

async function onConfirm(record) {
  if (!pending.value || !currentSessionId.value) return
  error.value = ''
  try {
    const data = await confirmAction(currentSessionId.value, pending.value.action_id, record)
    pending.value = null
    confirmMessage.value = data.written ? '' : '未写入：可能已存在或台账被拦截，请看会话中的工具结果'
    await loadMessages(currentSessionId.value)
  } catch (err) {
    confirmMessage.value = err.message
  }
}

async function onReject() {
  if (!pending.value || !currentSessionId.value) return
  try {
    await rejectAction(currentSessionId.value, pending.value.action_id)
    pending.value = null
    confirmMessage.value = ''
    await loadMessages(currentSessionId.value)
  } catch (err) {
    confirmMessage.value = err.message
  }
}

async function onHandoff() {
  if (!currentSessionId.value) return
  try {
    const data = await generateHandoff(currentSessionId.value)
    handoff.value = data.markdown
  } catch (err) {
    showError(err)
  }
}

function onProfileChanged(newSettings) {
  settings.value = newSettings
}

async function openInboxItem(item) {
  error.value = ''
  try {
    const detail = await getInboxItem(item.id)
    inboxTarget.value = {
      action_id: item.id,
      tool: 'append_invoice',
      preview: detail.record || {},
    }
    inboxMessage.value = detail.error || detail.message || ''
  } catch (err) {
    showError(err)
  }
}

async function confirmInbox(record) {
  if (!inboxTarget.value) return
  error.value = ''
  try {
    const data = await confirmInboxItem(inboxTarget.value.action_id, record)
    if (data.status === 'confirmed') {
      inboxTarget.value = null
      inboxMessage.value = ''
    } else {
      inboxMessage.value = data.message || '未写入：可能已存在'
    }
  } catch (err) {
    inboxMessage.value = err.message
  }
}

async function rejectInbox() {
  if (!inboxTarget.value) return
  error.value = ''
  try {
    await rejectInboxItem(inboxTarget.value.action_id)
    inboxTarget.value = null
    inboxMessage.value = ''
  } catch (err) {
    inboxMessage.value = err.message
  }
}
</script>

<style scoped>
.app {
  height: 100vh;
  display: flex;
  flex-direction: column;
}
.topbar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 16px;
  background: #1e293b;
  color: #fff;
}
.badge {
  font-size: 12px;
  background: #334155;
  padding: 2px 8px;
  border-radius: 999px;
}
.error {
  color: #fca5a5;
  font-size: 13px;
}
.layout {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 220px 1fr 380px;
  gap: 12px;
  padding: 12px;
}
.sidebar {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
}
.new-session {
  padding: 8px;
  border: none;
  border-radius: 6px;
  background: #2563eb;
  color: #fff;
}
.session-list {
  list-style: none;
  padding: 0;
  margin: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.session-list li {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 8px;
  cursor: pointer;
}
.session-list li.active {
  border-color: #2563eb;
}
.session-title {
  font-size: 14px;
}
.session-meta {
  font-size: 11px;
  color: #64748b;
  margin-top: 2px;
}
.center {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
}
.center :deep(.chat-panel) {
  flex: 1;
}
.handoff {
  max-height: 200px;
  overflow: auto;
  background: #fff;
  border-radius: 8px;
  padding: 10px;
  font-size: 12px;
  white-space: pre-wrap;
  margin: 0;
}
.right {
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
}
</style>
