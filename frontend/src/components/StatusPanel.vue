<script setup>
defineProps({
  statusMessage: { type: String, default: '' },
  statusTone: { type: String, default: 'info' },
  hasSession: { type: Boolean, default: false },
})

const emit = defineEmits(['download-report', 'export-edited'])
</script>

<template>
  <div class="status" :data-tone="statusTone">
    <span>{{ statusMessage }}</span>
    <div class="status-actions">
      <button class="ghost" :disabled="!hasSession" type="button" @click="emit('download-report')">
        Download error report
      </button>
      <button class="ghost" :disabled="!hasSession" type="button" @click="emit('export-edited')">
        Export edited sheet
      </button>
    </div>
  </div>
</template>

