<template>
  <section class="settings-panel">
    <h3>模型设置</h3>
    <label class="field">
      <span>模型 profile</span>
      <select v-model="selected" :disabled="saving" @change="change">
        <option v-for="profile in profiles" :key="profile.name" :value="profile.name">
          {{ profile.name }} · {{ profile.location }} · {{ profile.model }}
        </option>
      </select>
    </label>
    <p v-if="error" class="error">{{ error }}</p>
    <p class="meta">表格路径：{{ settings?.sheet_path || '（未配置）' }}</p>
    <p class="meta">隐私模式：{{ settings?.privacy_mode }}</p>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { switchProfile } from '../api.js'

const props = defineProps({ settings: { type: Object, default: null } })
const emit = defineEmits(['profile-changed'])

const selected = ref('')
const saving = ref(false)
const error = ref('')

const profiles = computed(() => props.settings?.profiles || [])

watch(
  () => props.settings,
  (value) => {
    selected.value = value?.profile || ''
  },
  { immediate: true, deep: true },
)

async function change() {
  if (!props.settings || selected.value === props.settings.profile) return
  error.value = ''
  saving.value = true
  try {
    const data = await switchProfile(selected.value)
    emit('profile-changed', data)
  } catch (err) {
    error.value = err.message
    selected.value = props.settings.profile
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.settings-panel {
  background: #fff;
  border-radius: 8px;
  padding: 12px;
  border: 1px solid #e2e8f0;
}
.settings-panel h3 {
  margin: 0 0 8px;
  font-size: 16px;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 13px;
}
.field select {
  padding: 6px;
}
.meta {
  margin: 6px 0 0;
  font-size: 12px;
  color: #64748b;
  word-break: break-all;
}
.error {
  color: #dc2626;
  font-size: 13px;
}
</style>
