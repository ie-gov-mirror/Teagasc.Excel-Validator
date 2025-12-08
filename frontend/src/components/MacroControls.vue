<script setup>
const props = defineProps({
  isRecording: { type: Boolean, default: false },
  datasetLoaded: { type: Boolean, default: false },
  recordedStepsLength: { type: Number, default: 0 },
  hasRecordedSteps: { type: Boolean, default: false },
})

const emit = defineEmits(['start', 'stop', 'download', 'upload'])

function handleFileChange(event) {
  emit('upload', event)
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
    <button class="ghost upload-macro" :class="{ 'ghost--disabled': !datasetLoaded }">
      <span>Run macro</span>
      <input accept=".json" :disabled="!datasetLoaded" type="file" @change="handleFileChange" />
    </button>
  </div>
</template>

