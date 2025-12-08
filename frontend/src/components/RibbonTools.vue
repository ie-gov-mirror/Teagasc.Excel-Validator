<script setup>
const props = defineProps({
  typeOptions: { type: Array, default: () => [] },
  hasSelectedColumns: { type: Boolean, default: false },
  hasSelectedRows: { type: Boolean, default: false },
  canUndo: { type: Boolean, default: false },
  canRedo: { type: Boolean, default: false },
  showErrorsOnly: { type: Boolean, default: false },
  errorsLength: { type: Number, default: 0 },
  selectedColumnLabel: { type: String, default: 'None' },
  canDetectTrailing: { type: Boolean, default: false },
})

const emit = defineEmits([
  'undo',
  'redo',
  'type-change',
  'format-change',
  'check-duplicates',
  'detect-trailing',
  'toggle-errors',
  'delete-selection',
])
</script>

<template>
  <div class="ribbon glass-panel">
    <div class="ribbon-info">
      <div class="ribbon-actions ribbon-actions--top">
        <button class="ghost icon-button" :disabled="!canUndo" type="button" @click="emit('undo')" title="Undo">
          ↺
        </button>
        <button class="ghost icon-button" :disabled="!canRedo" type="button" @click="emit('redo')" title="Redo">
          ↻
        </button>
      </div>
      <p>Selected columns:</p>
      <strong>{{ selectedColumnLabel }}</strong>
    </div>
    <div class="ribbon-actions">
      <select class="ribbon-select" :disabled="!hasSelectedColumns" @change="emit('type-change', $event)">
        <option value="">Set data type</option>
        <option value="auto">Auto detect</option>
        <option v-for="option in typeOptions" :key="option.value" :value="option.value">
          {{ option.label }}
        </option>
      </select>
      <select class="ribbon-select" :disabled="!hasSelectedColumns" @change="emit('format-change', $event)">
        <option value="">Format</option>
        <option value="lowercase">lowercase</option>
        <option value="uppercase">UPPERCASE</option>
        <option value="capitalise">Capitalise Each Word</option>
        <option value="trim">Trim</option>
      </select>
      <button class="ghost" :disabled="!hasSelectedColumns" type="button" @click="emit('check-duplicates')">
        Check duplicates
      </button>
      <button class="ghost" :disabled="!props.canDetectTrailing" type="button" @click="emit('detect-trailing')">
        Detect trailing spaces
      </button>
      <button
        class="ghost"
        :class="{ 'ghost--active': showErrorsOnly }"
        :disabled="!errorsLength"
        type="button"
        @click="emit('toggle-errors')"
      >
        {{ showErrorsOnly ? 'Show all rows' : 'Only errors' }}
      </button>
      <button class="danger" :disabled="!hasSelectedColumns && !hasSelectedRows" type="button" @click="emit('delete-selection')">
        Delete
      </button>
    </div>
  </div>
</template>

