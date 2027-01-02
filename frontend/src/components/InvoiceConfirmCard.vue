<template>
  <section v-if="pending" class="confirm-card">
    <h3>{{ title }}</h3>
    <p v-if="message" class="warning">{{ message }}</p>
    <form @submit.prevent="submit">
      <label v-for="field in fields" :key="field" class="field">
        <span>{{ labels[field] }}（{{ field }}）</span>
        <input v-model="form[field]" type="text" :placeholder="labels[field]" :disabled="disabled" />
      </label>
      <div class="actions">
        <button type="submit" :disabled="disabled">确认写入</button>
        <button type="button" :disabled="disabled" class="secondary" @click="emit('reject')">放弃</button>
      </div>
    </form>
  </section>
</template>

<script setup>
import { reactive, watch } from 'vue'

const labels = {
  invoice_type: '发票类型',
  invoice_code: '发票代码',
  invoice_number: '发票号码',
  issue_date: '开票日期',
  buyer_name: '购买方名称',
  buyer_tax_id: '购买方税号',
  seller_name: '销售方名称',
  seller_tax_id: '销售方税号',
  items: '项目名称',
  amount_excl_tax: '金额(不含税)',
  tax_rate: '税率',
  tax_amount: '税额',
  total: '价税合计',
}
const fields = Object.keys(labels)

const props = defineProps({
  pending: { type: Object, default: null },
  message: { type: String, default: '' },
  disabled: Boolean,
  title: { type: String, default: '确认写入台账' },
})
const emit = defineEmits(['confirm', 'reject'])

const form = reactive({})

function resetForm() {
  const preview = props.pending?.preview || {}
  for (const field of fields) {
    const value = preview[field]
    form[field] = value === null || value === undefined ? '' : String(value)
  }
}

watch(() => props.pending, resetForm, { immediate: true, deep: true })

function submit() {
  const record = {}
  for (const field of fields) {
    const raw = form[field]
    const value = typeof raw === 'string' ? raw.trim() : raw
    record[field] = value === '' || value === null || value === undefined ? null : value
  }
  emit('confirm', record)
}
</script>

<style scoped>
.confirm-card {
  background: #fff;
  border-radius: 8px;
  padding: 12px;
  border: 1px solid #e2e8f0;
}
.confirm-card h3 {
  margin: 0 0 8px;
  font-size: 16px;
}
.warning {
  color: #b45309;
  background: #fffbeb;
  padding: 6px 8px;
  border-radius: 6px;
  font-size: 13px;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin-bottom: 6px;
  font-size: 13px;
}
.field input {
  padding: 6px;
}
.actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}
.secondary {
  background: #e2e8f0;
  border: none;
  border-radius: 4px;
  padding: 6px 10px;
}
</style>
