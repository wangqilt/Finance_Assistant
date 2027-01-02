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
        <button class="new-session" :disabled="locked" @click="createNewSession">+ 新建会话</button>
        <ul class="session-list">
          <li
            v-for="session in sessions"
            :key="session.id"
            :class="{ active: session.id === currentSessionId }"
            :aria-disabled="locked"
            @click="selectSession(session.id)"
          >
            <div class="session-title">{{ session.title }}</div>
            <div class="session-meta">{{ session.profile }} · {{ session.updated_at }}</div>
          </li>
        </ul>
      </aside>

      <section class="center">
        <ChatPanel
          :key="currentSessionId"
          :messages="messages"
          :disabled="cannotSend"
          @send="onSend"
          @handoff="onHandoff"
        />
        <pre v-if="handoff" class="handoff">{{ handoff }}</pre>
      </section>

      <aside class="right">
        <DropZone :key="previewKey" :disabled="cannotSend" @uploading="uploading = $event" @uploaded="onUploaded" />
        <button v-if="interrupted" :disabled="locked" @click="resumeTools">继续上次中断的工具调用</button>
        <p v-if="confirmMessage" class="result" role="status">{{ confirmMessage }}</p>
        <InvoiceConfirmCard
          :pending="pending"
          :disabled="locked"
          @confirm="resolveAction"
          @reject="resolveAction(null)"
        />
        <MobileUploadPanel v-if="settings?.mobile_enabled" ref="mobilePanel" @open-item="openInboxItem" />
        <InvoiceConfirmCard
          :pending="inboxTarget"
          :message="inboxMessage"
          :disabled="inboxBusy"
          title="确认手机发票"
          @confirm="confirmInbox"
          @reject="rejectInbox"
        />
        <SettingsPanel :settings="settings" @profile-changed="onProfileChanged" />
      </aside>
    </main>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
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
  resumeSession,
  sendChat,
} from './api.js'

const settings = ref(null)
const sessions = ref([])
const currentSessionId = ref(null)
const messages = ref([])
const pending = ref(null)
const confirmMessage = ref('')
const busy = ref(false)
const uploading = ref(false)
const locked = computed(() => busy.value || uploading.value)
const interrupted = ref(false)
const cannotSend = computed(() => locked.value || !!pending.value || interrupted.value)
const previewKey = ref(0)
const mobilePanel = ref(null)
const inboxBusy = ref(false)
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
  if (locked.value || currentSessionId.value === sessionId) return
  busy.value = true
  error.value = ''
  try {
    await loadMessages(sessionId)
    currentSessionId.value = sessionId
    handoff.value = ''
    confirmMessage.value = ''
    previewKey.value++
  } catch (err) {
    showError(err)
  } finally {
    busy.value = false
  }
}

async function createNewSession() {
  if (locked.value) return
  busy.value = true
  error.value = ''
  try {
    const data = await createSession('')
    currentSessionId.value = data.session_id
    messages.value = []
    pending.value = null
    interrupted.value = false
    confirmMessage.value = ''
    handoff.value = ''
    previewKey.value++
    await refreshSessions()
  } catch (err) {
    showError(err)
  } finally {
    busy.value = false
  }
}

async function loadMessages(sessionId) {
  const data = await getMessages(sessionId)
  messages.value = data.messages || []
  pending.value = data.pending || null
  interrupted.value = !!data.interrupted
}

async function sendText(text, imageId = null) {
  if (busy.value || pending.value || interrupted.value) return
  busy.value = true
  error.value = ''
  confirmMessage.value = ''
  handoff.value = ''
  try {
    const sessionId = await ensureSession()
    const data = await sendChat(sessionId, text, imageId)
    pending.value = data.pending || null
    await loadMessages(sessionId)
    await refreshSessions()
  } catch (err) {
    showError(err)
  } finally {
    busy.value = false
  }
}

function onSend(text) {
  sendText(text)
}

function onUploaded({ imageId }) {
  sendText('归档这张发票', imageId)
}

async function resumeTools() {
  if (locked.value || !interrupted.value) return
  busy.value = true
  error.value = ''
  try {
    const data = await resumeSession(currentSessionId.value)
    await loadMessages(currentSessionId.value)
    if (data.followup_error) error.value = `后续模型回复失败：${data.followup_error}`
  } catch (err) {
    showError(err)
  } finally {
    busy.value = false
  }
}

async function resolveAction(record) {
  if (locked.value || !pending.value || !currentSessionId.value) return
  busy.value = true
  error.value = ''
  confirmMessage.value = ''
  const id = currentSessionId.value
  const actionId = pending.value.action_id
  try {
    const data = record === null
      ? await rejectAction(id, actionId)
      : await confirmAction(id, actionId, record)
    pending.value = data.pending || null
    confirmMessage.value = `台账结果：${data.message}`
    if (data.followup_error) confirmMessage.value += `。后续模型回复失败：${data.followup_error}`
    await loadMessages(id)
  } catch (err) {
    showError(err)
  } finally {
    busy.value = false
  }
}

async function onHandoff() {
  if (locked.value || !currentSessionId.value) return
  busy.value = true
  try {
    const data = await generateHandoff(currentSessionId.value)
    handoff.value = data.markdown
  } catch (err) {
    showError(err)
  } finally {
    busy.value = false
  }
}

function onProfileChanged(newSettings) {
  settings.value = newSettings
}

async function openInboxItem(item) {
  if (inboxBusy.value || item.status !== 'pending_confirmation') return
  inboxBusy.value = true
  error.value = ''
  try {
    const detail = await getInboxItem(item.id)
    if (detail.status !== 'pending_confirmation') {
      inboxTarget.value = null
      await mobilePanel.value?.refresh()
      return
    }
    inboxTarget.value = {
      action_id: item.id,
      tool: 'append_invoice',
      preview: detail.record || {},
    }
    inboxMessage.value = detail.error || detail.message ||
      (detail.duplicate ? '台账中已存在相同发票，请核对后再操作。' : '')
  } catch (err) {
    showError(err)
  } finally {
    inboxBusy.value = false
  }
}

async function confirmInbox(record) {
  if (inboxBusy.value || !inboxTarget.value) return
  inboxBusy.value = true
  error.value = ''
  try {
    const data = await confirmInboxItem(inboxTarget.value.action_id, record)
    if (data.status === 'confirmed') {
      inboxTarget.value = null
      inboxMessage.value = ''
    } else {
      inboxMessage.value = data.message || '未写入：可能已存在'
    }
    await mobilePanel.value?.refresh()
  } catch (err) {
    inboxMessage.value = err.message
  } finally {
    inboxBusy.value = false
  }
}

async function rejectInbox() {
  if (inboxBusy.value || !inboxTarget.value) return
  inboxBusy.value = true
  error.value = ''
  try {
    await rejectInboxItem(inboxTarget.value.action_id)
    inboxTarget.value = null
    inboxMessage.value = ''
    await mobilePanel.value?.refresh()
  } catch (err) {
    inboxMessage.value = err.message
  } finally {
    inboxBusy.value = false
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
.result {
  margin: 0;
  padding: 10px;
  background: #fff;
  border-left: 3px solid #2563eb;
  overflow-wrap: anywhere;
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
.session-list li[aria-disabled="true"] {
  cursor: wait;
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
