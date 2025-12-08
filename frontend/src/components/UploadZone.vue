<script setup>
import { computed } from 'vue'

const props = defineProps({
  dragActive: { type: Boolean, default: false },
  handlers: { type: Object, default: () => ({}) },
  isUploading: { type: Boolean, default: false },
  fileName: { type: String, default: '' },
  sheetNames: { type: Array, default: () => [] },
  sheetName: { type: String, default: '' },
  hasSession: { type: Boolean, default: false },
  fileInputRef: { type: [Function, Object], default: null },
})

const emit = defineEmits(['open-dialog', 'file-change', 'sheet-change'])

const hasSheets = computed(() => (props.sheetNames || []).length > 0)
</script>

<template>
  <section
    class="upload-zone glass-panel"
    :class="{ 'upload-zone--active': dragActive }"
    v-on="handlers"
    @click="emit('open-dialog')"
  >
    <input
      :ref="fileInputRef"
      class="sr-only"
      type="file"
      accept=".xls,.xlsx,.xlsm,.csv"
      @change="emit('file-change', $event)"
    />
    <p class="upload-title">{{ hasSession ? 'Upload a new workbook' : 'Drop your Excel workbook' }}</p>
    <p class="upload-subtitle">
      Drag and drop a Excel sheet or click to browse. All files are stores locally in your browser.
    </p>
    <button class="primary" :disabled="isUploading" type="button">
      {{ isUploading ? 'Uploading...' : 'Select File' }}
    </button>
    <p v-if="fileName" class="file-name">Current file: {{ fileName }}</p>
    <div v-if="hasSheets" class="sheet-switcher" @click.stop>
      <label for="sheet-select" @click.stop>Sheet:</label>
      <select id="sheet-select" :value="sheetName" @click.stop @change="emit('sheet-change', $event)">
        <option v-for="name in sheetNames" :key="name" :value="name">
          {{ name }}
        </option>
      </select>
    </div>
  </section>
</template>

