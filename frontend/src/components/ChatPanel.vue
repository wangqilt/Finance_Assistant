<template>
  <section class="chat-panel">
    <div class="messages">
      <div v-if="messages.length === 0" class="empty muted">还没有消息，拖一张发票或直接提问</div>
      <div v-for="(message, index) in visibleMessages" :key="index" class="message" :class="message.role">
        <template v-if="message.role === 'user'">
          <div class="bubble">{{ message.content }}</div>
        </template>
        <template v-else-if="message.role === 'assistant'">
          <div class="bubble">
            <div v-if="message.tool_calls?.length" class="tool-call">
              调用工具：{{ message.tool_calls.map((call) => call.function.name).join('、') }}
            </div>
            <div v-if="message.content">{{ message.content }}</div>
          </div>
        </template>
        <template v-else-if="message.role === 'tool'">
          <details class="tool-result">
            <summary>{{ toolSummary(message.content) }}</summary>
            <pre>{{ String(message.content || '').slice(0, 200) }}</pre>
          </details>
        </template>
      </div>
    </div>
    <form class="composer" @submit.prevent="send">
      <input v-model="text" :disabled="disabled" placeholder="输入消息，例如：归档这张发票" />
      <button type="submit" :disabled="disabled">发送</button>
      <button type="button" class="secondary" :disabled="disabled" @click="emit('handoff')">生成交接</button>
    </form>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({ messages: { type: Array, default: () => [] }, disabled: Boolean })
const emit = defineEmits(['send', 'handoff'])
const text = ref('')

const visibleMessages = computed(() =>
  props.messages.filter((message) => message.role !== 'system'),
)

function toolSummary(content) {
  if (content === '用户已取消本次写入') return `台账结果：${content}`
  if (typeof content !== 'string' || !content.startsWith('{')) return '工具结果'
  try {
    const result = JSON.parse(content)
    if (result.status === 'written' || result.status === 'duplicate') return `台账结果：${result.message}`
    return result.error ? `工具错误：${result.error}` : '工具结果'
  } catch (err) {
    if (err instanceof SyntaxError) return '工具结果（非标准 JSON）'
    throw err
  }
}

function send() {
  const value = text.value.trim()
  if (!value || props.disabled) return
  text.value = ''
  emit('send', value)
}
</script>

<style scoped>
.chat-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  background: #fff;
  border-radius: 8px;
  overflow: hidden;
}
.messages {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.empty {
  text-align: center;
  margin-top: 40px;
}
.muted {
  color: #64748b;
  font-size: 13px;
}
.message {
  display: flex;
}
.message.user {
  justify-content: flex-end;
}
.bubble {
  max-width: 80%;
  padding: 8px 12px;
  border-radius: 8px;
  white-space: pre-wrap;
  word-break: break-word;
  background: #f1f5f9;
}
.message.user .bubble {
  background: #2563eb;
  color: #fff;
}
.tool-call {
  font-size: 12px;
  color: #64748b;
  margin-bottom: 4px;
}
.tool-result {
  font-size: 12px;
  color: #475569;
  width: 100%;
}
.tool-result pre {
  white-space: pre-wrap;
  word-break: break-all;
  background: #f8fafc;
  padding: 6px;
  border-radius: 6px;
}
.composer {
  display: flex;
  gap: 8px;
  padding: 12px;
  border-top: 1px solid #e2e8f0;
}
.composer input {
  flex: 1;
  padding: 8px;
}
.composer button {
  padding: 8px 12px;
}
.secondary {
  background: #e2e8f0;
  border: none;
  border-radius: 4px;
}
</style>
