<template>
  <section class="mobile-panel">
    <h3>手机上传</h3>
    <div v-if="error" class="error">{{ error }}</div>

    <div class="qr-row">
      <img v-if="qrSrc" :src="qrSrc" alt="手机扫码上传二维码" class="qr" />
      <div class="link-box">
        <div class="muted">手机与电脑连同一 Wi-Fi，扫码拍照上传</div>
        <input :value="link?.url || ''" readonly class="link-input" />
        <div class="buttons">
          <button type="button" @click="copyLink">复制链接</button>
          <button type="button" class="secondary" @click="refreshQr">刷新二维码</button>
        </div>
      </div>
    </div>

    <div v-if="candidates.length > 1" class="candidate-row">
      <span class="muted">局域网地址：</span>
      <select v-model="selectedIp" @change="refresh">
        <option v-for="ip in candidates" :key="ip" :value="ip">{{ ip }}</option>
      </select>
    </div>

    <p class="conn-status">
      {{ link?.last_mobile_seen_at ? `手机已连接（上次：${link.last_mobile_seen_at}）` : '等待手机扫码' }}
    </p>

    <ul class="inbox-list">
      <li
        v-for="item in items"
        :key="item.id"
        class="inbox-item"
        :class="{ selectable: item.status === 'pending_confirmation' }"
        @click="item.status === 'pending_confirmation' && emit('open-item', item)"
      >
        <img :src="inboxImageUrl(item.id)" alt="缩略图" class="thumb" />
        <div class="item-main">
          <div class="item-time">{{ item.created_at }}</div>
          <div class="item-summary">
            {{ item.record?.seller_name || '—' }}
            <span v-if="item.record?.total"> · ¥{{ item.record.total }}</span>
          </div>
          <div class="item-status" :class="item.status">{{ statusLabel(item.status) }}</div>
          <div v-if="item.error" class="item-error">{{ item.error }}</div>
        </div>
        <button
          v-if="item.status === 'failed'"
          type="button"
          class="secondary retry"
          @click.stop="retry(item)"
        >
          重试
        </button>
      </li>
    </ul>
    <div v-if="!inboxError && items.length === 0" class="muted empty">收件箱为空</div>
    <div v-if="inboxError" class="error">{{ inboxError }}</div>
  </section>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import {
  getMobileLink,
  inboxImageUrl,
  listInbox,
  retryInboxItem,
  rotateMobileToken,
} from '../api.js'

const emit = defineEmits(['open-item'])

const link = ref(null)
const items = ref([])
const selectedIp = ref('')
const error = ref('')
const inboxError = ref('')
const cacheBust = ref(0)
let timer = null

const candidates = computed(() => link.value?.candidates || [])
const qrSrc = computed(() => {
  const ip = link.value?.lan_ip
  if (!ip) return ''
  return `/api/mobile/qr.svg?ip=${encodeURIComponent(ip)}&t=${cacheBust.value}`
})

const statusLabels = {
  uploaded: '识别中',
  processing: '识别中',
  pending_confirmation: '待确认',
  failed: '识别失败',
  confirmed: '已写入',
  dismissed: '已忽略',
}

function statusLabel(status) {
  return statusLabels[status] || status
}

async function refresh() {
  const [linkResult, inboxResult] = await Promise.allSettled([
    getMobileLink(selectedIp.value || undefined),
    listInbox(),
  ])
  if (inboxResult.status === 'fulfilled') {
    items.value = inboxResult.value.items
    inboxError.value = ''
  } else {
    inboxError.value = inboxResult.reason.message
  }
  if (linkResult.status === 'fulfilled') {
    const linkData = linkResult.value
    link.value = linkData
    if (linkData.lan_ip && (!selectedIp.value || !linkData.candidates?.includes(selectedIp.value))) {
      selectedIp.value = linkData.lan_ip
    }
    error.value = ''
  } else {
    link.value = null
    error.value = linkResult.reason.message
  }
}

defineExpose({ refresh })

async function refreshQr() {
  try {
    await rotateMobileToken()
    cacheBust.value += 1
    selectedIp.value = ''
    await refresh()
  } catch (err) {
    error.value = err.message
  }
}

async function copyLink() {
  if (!link.value?.url) return
  try {
    await navigator.clipboard.writeText(link.value.url)
  } catch (err) {
    error.value = '复制失败，请手动选择链接复制'
  }
}

async function retry(item) {
  try {
    await retryInboxItem(item.id)
    await refresh()
  } catch (err) {
    error.value = err.message
  }
}

onMounted(() => {
  refresh()
  timer = setInterval(refresh, 2000)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.mobile-panel {
  background: #fff;
  border-radius: 8px;
  padding: 12px;
  border: 1px solid #e2e8f0;
}
.mobile-panel h3 {
  margin: 0 0 8px;
  font-size: 16px;
}
.qr-row {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}
.qr {
  width: 120px;
  height: 120px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
}
.link-box {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.link-input {
  font-size: 11px;
  padding: 4px;
  width: 100%;
}
.buttons {
  display: flex;
  gap: 6px;
}
.buttons button {
  padding: 4px 8px;
  font-size: 12px;
}
.secondary {
  background: #e2e8f0;
  border: none;
  border-radius: 4px;
  padding: 4px 8px;
}
.candidate-row {
  margin-top: 8px;
  font-size: 12px;
}
.conn-status {
  font-size: 12px;
  color: #475569;
  margin: 8px 0;
}
.inbox-list {
  list-style: none;
  padding: 0;
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 260px;
  overflow-y: auto;
}
.inbox-item {
  display: flex;
  gap: 8px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 6px;
}
.inbox-item.selectable {
  cursor: pointer;
}
.thumb {
  width: 48px;
  height: 48px;
  object-fit: cover;
  border-radius: 4px;
  background: #f1f5f9;
}
.item-main {
  flex: 1;
  min-width: 0;
  font-size: 12px;
}
.item-time,
.item-summary {
  color: #334155;
}
.item-status {
  margin-top: 2px;
  font-weight: 600;
}
.item-status.confirmed {
  color: #15803d;
}
.item-status.failed {
  color: #dc2626;
}
.item-status.pending_confirmation {
  color: #b45309;
}
.item-error {
  color: #dc2626;
  font-size: 11px;
  white-space: pre-wrap;
}
.muted {
  color: #64748b;
  font-size: 12px;
}
.empty {
  text-align: center;
  padding: 8px;
}
.error {
  color: #dc2626;
  font-size: 13px;
  margin-bottom: 6px;
}
</style>
