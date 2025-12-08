<script setup>
import { ref } from 'vue'

const props = defineProps({
  isRecording: { type: Boolean, default: false },
  datasetLoaded: { type: Boolean, default: false },
  recordedStepsLength: { type: Number, default: 0 },
  hasRecordedSteps: { type: Boolean, default: false },
})

const emit = defineEmits(['start', 'stop', 'download', 'upload'])

const fileInputRef = ref(null)

function handleFileChange(event) {
  emit('upload', event)
}

function triggerMacroUpload() {
  if (!props.datasetLoaded) return
  fileInputRef.value?.click()
}
</script>

<template>
  <div class="macro-controls">
    <button v-if="!isRecording" class="ghost" type="button" :disabled="!datasetLoaded" @click="emit('start')">
      ▶ &nbsp; Start recording
    </button>
    <button v-else class="ghost ghost--active" type="button" @click="emit('stop')">
      ⏹ &nbsp; Stop recording ({{ recordedStepsLength }} steps)
    </button>
    <button class="ghost" :disabled="!hasRecordedSteps" type="button" @click="emit('download')">
      Download macro
    </button>
    <button class="ghost upload-macro" type="button" :disabled="!datasetLoaded" @click="triggerMacroUpload">
      Run macro
    </button>
    <input
      ref="fileInputRef"
      class="sr-only"
      accept=".json"
      type="file"
      :disabled="!datasetLoaded"
      @change="handleFileChange"
    />
  </div>
</template>

