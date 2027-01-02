<template>
  <div
    class="drop-zone"
    :class="{ dragging, disabled }"
    @dragover.prevent="dragging = true"
    @dragleave.prevent="dragging = false"
    @drop.prevent="onDrop"
    @click="pickFile"
  >
    <input
      ref="fileInput"
      type="file"
      accept="image/*"
      class="hidden-input"
      :disabled="disabled"
      @click.stop
      @change="onInputChange"
    />
    <p class="drop-title">拖拽发票图片到这里，或点击选择</p>
    <p v-if="uploading" class="muted">上传中：{{ lastFilename }}</p>
    <p v-if="error" class="error">{{ error }}</p>
    <div v-if="previewUrl" class="preview">
      <img :src="previewUrl" alt="发票预览" />
      <span class="muted">{{ lastFilename }}</span>
    </div>
  </div>
</template>

<script setup>
import { onUnmounted, ref } from 'vue'
import { uploadImage } from '../api.js'

const props = defineProps({ disabled: Boolean })
const emit = defineEmits(['uploaded', 'uploading'])

const dragging = ref(false)
const uploading = ref(false)
const error = ref('')
const lastFilename = ref('')
const previewUrl = ref('')
const fileInput = ref(null)

function pickFile() {
  if (!props.disabled && !uploading.value) fileInput.value?.click()
}

function onInputChange(event) {
  const files = event.target.files
  handleFiles(files)
  event.target.value = ''
}

function onDrop(event) {
  dragging.value = false
  handleFiles(event.dataTransfer?.files)
}

async function handleFiles(files) {
  const file = files && files[0]
  if (!file || props.disabled || uploading.value) return
  error.value = ''
  uploading.value = true
  emit('uploading', true)
  lastFilename.value = file.name
  try {
    const data = await uploadImage(file)
    if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = URL.createObjectURL(file)
    emit('uploaded', { imageId: data.image_id, filename: data.filename })
  } catch (err) {
    error.value = err.message
  } finally {
    uploading.value = false
    emit('uploading', false)
  }
}

onUnmounted(() => {
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
})
</script>

<style scoped>
.drop-zone {
  border: 2px dashed #94a3b8;
  border-radius: 8px;
  padding: 16px;
  text-align: center;
  background: #fff;
  cursor: pointer;
}
.drop-zone.dragging {
  border-color: #2563eb;
  background: #eff6ff;
}
.drop-zone.disabled {
  cursor: not-allowed;
  opacity: 0.7;
}
.hidden-input {
  display: none;
}
.drop-title {
  margin: 0 0 8px;
}
.muted {
  color: #64748b;
  font-size: 13px;
}
.error {
  color: #dc2626;
  font-size: 13px;
}
.preview img {
  max-width: 100%;
  max-height: 160px;
  border-radius: 6px;
  display: block;
  margin: 8px auto;
}
</style>
