<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { removeDuplicateRows, switchSheet, uploadWorkbook, validateWorkbook } from './services/api'
import { buildValidationPayload } from './workers/validationClient'
import UploadZone from './components/UploadZone.vue'
import StatusPanel from './components/StatusPanel.vue'
import RibbonTools from './components/RibbonTools.vue'
import MacroControls from './components/MacroControls.vue'
import GridWindow from './components/GridWindow.vue'

const API_BASE = import.meta.env.VITE_API_BASE ?? '/api'
const fileInput = ref(null)
const assignFileInputRef = (el) => {
  fileInput.value = el
}
const sessionId = ref('')
const fileName = ref('')
const sheetNames = ref([])
const sheetName = ref('')
const columns = ref([])
const rows = ref([])
const errors = ref([])
const duplicateGroups = ref([])
const duplicateGroupCount = ref(0)
const dragActive = ref(false)
const statusMessage = ref('Upload an Excel workbook to begin validating.')
const statusTone = ref('info')
const isUploading = ref(false)
const isValidating = ref(false)
const history = reactive({
  past: [],
  future: [],
  limit: 20,
})
const VALIDATION_DEBOUNCE_MS = 400
let validationTimer = null
let validationQueuedAfterRun = false
let uploadRequestId = 0
let sheetRequestId = 0

const typeOptions = [
  { value: 'decimal', label: 'Decimal number', base: 'float' },
  { value: 'integer', label: 'Whole number', base: 'integer' },
  { value: 'percentage', label: 'Percentage', base: 'float' },
  { value: 'currency', label: 'Currency', base: 'float' },
  { value: 'datetime', label: 'Date/time', base: 'date' },
  { value: 'date', label: 'Date', base: 'date' },
  { value: 'text', label: 'Text', base: 'string' },
  { value: 'boolean', label: 'True/False', base: 'boolean' },
]
const typeOptionMap = typeOptions.reduce((map, option) => {
  map[option.value] = option
  return map
}, {})
const baseTypeLabels = {
  string: 'Text',
  integer: 'Whole number',
  float: 'Decimal number',
  boolean: 'True/False',
  date: 'Date',
}
const formatLabels = {
  lowercase: 'lowercase',
  uppercase: 'uppercase',
  capitalise: 'capitalized',
  trim: 'trimmed',
}
const hasPerformanceAPI = typeof performance !== 'undefined'
function now() {
  return hasPerformanceAPI ? performance.now() : Date.now()
}
function startInteraction(name) {
  return {
    name,
    startedAt: now(),
  }
}
function endInteraction(marker, meta = null) {
  if (!marker) return
  const duration = now() - marker.startedAt
  const payload = {
    ...meta,
    duration: Number(duration.toFixed(1)),
  }
  // eslint-disable-next-line no-console
  console.debug(`[perf] ${marker.name}`, payload)
}
async function profileAsync(name, task, metaFactory = null) {
  const marker = startInteraction(name)
  try {
    return await task()
  } finally {
    endInteraction(marker, typeof metaFactory === 'function' ? metaFactory() : metaFactory)
  }
}
function profileSync(name, task, metaFactory = null) {
  const marker = startInteraction(name)
  try {
    return task()
  } finally {
    endInteraction(marker, typeof metaFactory === 'function' ? metaFactory() : metaFactory)
  }
}
const hasSession = computed(() => !!sessionId.value)
const datasetLoaded = computed(() => rows.value.length > 0)
const invalidCellMap = computed(() => {
  const set = new Set()
  errors.value.forEach((error) => {
    set.add(`${error.rowId}::${error.column}`)
  })
  return set
})
const duplicateRowIds = computed(() => {
  const ids = new Set()
  duplicateGroups.value.forEach((group) => group.forEach((rowId) => ids.add(rowId)))
  return ids
})
const errorRowIds = computed(() => {
  const ids = new Set()
  errors.value.forEach((error) => ids.add(error.rowId))
  return ids
})
const filterPairs = computed(() =>
  Object.entries(columnFilters).map(([column, values]) => [column, values]),
)
const filteredRows = computed(() => {
  let result = rows.value
  if (filterPairs.value.length) {
    result = result.filter((row) =>
      filterPairs.value.every(([column, values]) => {
        const cell = row.values[column]
        if (cell === undefined || cell === null) return false
        if (!values.size) return true
        return values.has(cell.toString())
      }),
    )
  }
  if (showErrorsOnly.value) {
    result = result.filter((row) => errorRowIds.value.has(row.rowId))
  }
  return result
})
const overrides = computed(() => {
  const map = {}
  columns.value.forEach((column) => {
    if (column.overrideType) {
      map[column.name] = getBaseType(column.overrideType)
    }
  })
  return map
})
const stats = computed(() => ({
  errors: errors.value.length,
  duplicates: duplicateGroupCount.value,
  rows: filteredRows.value.length,
  columns: columns.value.length,
}))
const editingColumn = ref('')
const editingValue = ref('')
const updateEditingValue = (value) => {
  editingValue.value = value
}
const headerInputRef = ref(null)
const assignHeaderInputRef = (el) => {
  headerInputRef.value = el
}
const focusedDuplicateRows = ref(new Set())
const focusedDuplicateGroups = ref([])
const selectedColumns = ref(new Set())
const lastSelectedIndex = ref(-1)
const selectedRows = ref(new Set())
const lastSelectedRowIndex = ref(-1)
const cellWarnings = ref([])
const cellWarningSet = computed(() => {
  const set = new Set()
  cellWarnings.value.forEach((warning) => {
    set.add(`${warning.rowId}::${warning.column}`)
  })
  return set
})
const dirtyRowIds = ref(new Set())
const forceFullValidation = ref(false)
const showErrorsOnly = ref(false)
const columnFilters = reactive({})
const filterDrafts = reactive({})
const filterSearchTerms = reactive({})
const columnValueCache = reactive({})
const filterMenuOpen = ref('')
const recordedSteps = ref([])
const macroMetadata = ref(null)
const isRecording = ref(false)
const isReplaying = ref(false)
const selectedColumnLabel = computed(() => {
  const names = Array.from(selectedColumns.value)
  if (!names.length) {
    return 'None'
  }
  if (names.length <= 3) {
    return names.join(', ')
  }
  return `${names.length} columns selected`
})
const hasSelectedColumns = computed(() => selectedColumns.value.size > 0)
const hasSelectedRows = computed(() => selectedRows.value.size > 0)
const canUndo = computed(() => history.past.length > 0)
const canRedo = computed(() => history.future.length > 0)
const hasMultipleSheets = computed(() => sheetNames.value.length > 1)
const hasRecordedSteps = computed(() => recordedSteps.value.length > 0)
const handleGlobalPointerDown = (event) => {
  const target = event.target
  if (
    filterMenuOpen.value &&
    !(target instanceof Element && (target.closest('.filter-popover') || target.closest('.header-filter')))
  ) {
    filterMenuOpen.value = ''
  }
  if (!editingColumn.value) return
  if (headerInputRef.value && target instanceof Element && headerInputRef.value.contains(target)) {
    return
  }
  finishColumnRename(true)
}

onMounted(() => {
  document.addEventListener('pointerdown', handleGlobalPointerDown, true)
})

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', handleGlobalPointerDown, true)
})

const uploadZoneHandlers = reactive({
  dragover: (event) => {
    event.preventDefault()
    dragActive.value = true
  },
  dragleave: (event) => {
    event.preventDefault()
    dragActive.value = false
  },
  drop: (event) => {
    event.preventDefault()
    dragActive.value = false
    const [file] = event.dataTransfer.files
    if (file) {
      processFile(file)
    }
  },
})

function openFileDialog() {
  fileInput.value?.click()
}

async function handleFileInput(event) {
  const [file] = event.target.files
  if (file) {
    await processFile(file)
    event.target.value = ''
  }
}

async function processFile(file) {
  const marker = startInteraction('uploadWorkbook')
  const requestId = ++uploadRequestId
  try {
    isUploading.value = true
    setStatus(`Uploading ${file.name}...`, 'info')
    const payload = await uploadWorkbook(file)
    if (requestId !== uploadRequestId) return
    fileName.value = file.name
    sessionId.value = payload.sessionId
    applyPayload(payload, { resetHistory: true })
    dirtyRowIds.value = new Set()
    forceFullValidation.value = false
    setStatus('Upload complete. Review highlighted cells or adjust column types.', 'success')
  } catch (error) {
    console.error(error)
    setStatus(error.message || 'Upload failed', 'error')
  } finally {
    isUploading.value = false
    endInteraction(marker, {
      rows: rows.value.length,
      columns: columns.value.length,
      sheet: sheetName.value || '',
    })
  }
}

async function handleSheetChange(event) {
  const nextSheet = event.target.value
  if (!sessionId.value || !nextSheet || nextSheet === sheetName.value) return
  const requestId = ++sheetRequestId
  try {
    setStatus(`Loading sheet "${nextSheet}"...`, 'info')
    const payload = await switchSheet(sessionId.value, nextSheet)
    if (requestId !== sheetRequestId) return
    applyPayload(payload, { resetHistory: true })
    dirtyRowIds.value = new Set()
    forceFullValidation.value = false
    setStatus(`Loaded sheet "${nextSheet}".`, 'success')
  } catch (error) {
    console.error(error)
    setStatus(error.message || 'Failed to switch sheet', 'error')
  }
}

async function revalidateData() {
  if (!sessionId.value) return
  if (validationTimer) {
    clearTimeout(validationTimer)
    validationTimer = null
  }
  await profileAsync(
    'revalidateData',
    async () => {
      try {
        isValidating.value = true
        setStatus('Re-validating grid...', 'info')
        const preparedPayload = await buildValidationPayload(rows.value, columns.value, {
          dirtyRowIds: dirtyRowIds.value,
          forceFull: forceFullValidation.value,
        })
        const payload = await validateWorkbook(
          sessionId.value,
          preparedPayload.rows,
          preparedPayload.rowsDelta,
          overrides.value,
          preparedPayload.columns,
        )
        applyPayload(payload, { preserveUI: true })
        dirtyRowIds.value = new Set()
        forceFullValidation.value = false
        setStatus('Validation updated. Download a report or continue fixing cells.', 'success')
      } catch (error) {
        console.error(error)
        setStatus(error.message || 'Validation failed', 'error')
        throw error
      } finally {
        isValidating.value = false
      }
    },
    () => ({
      rows: rows.value.length,
      columns: columns.value.length,
      overrides: Object.keys(overrides.value || {}).length,
    }),
  )
  if (validationQueuedAfterRun) {
    validationQueuedAfterRun = false
    Promise.resolve().then(() => {
      revalidateData()
    })
  }
}

async function removeDuplicates(group) {
  if (!sessionId.value || group.length <= 1) return
  const [, ...toRemove] = group
  if (!toRemove.length) {
    setStatus('Nothing to remove. The first row in each group is preserved.', 'info')
    return
  }
  try {
    setStatus('Removing selected duplicates...', 'info')
    const beforeState = snapshotState()
    const payload = await removeDuplicateRows(sessionId.value, toRemove)
    applyPayload(payload)
    dirtyRowIds.value = new Set()
    forceFullValidation.value = false
    pushSnapshotHistory(beforeState)
    setStatus('Duplicates removed. Re-run validation to confirm clean data.', 'success')
  } catch (error) {
    console.error(error)
    setStatus(error.message || 'Could not remove duplicates', 'error')
  }
}

async function triggerReportDownload() {
  try {
    setStatus('Preparing Excel report...', 'info')
    const response = await fetch(`${API_BASE}/report`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        rows: serializeRows(rows.value),
        columns: columns.value,
        errors: errors.value,
      }),
    })
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}))
      throw new Error(detail?.detail || 'Failed to download report')
    }
    const blob = await response.blob()
    downloadBlob(blob, `${fileName.value?.replace(/\.[^.]+$/, '') || 'validation'}-report.xlsx`)
    setStatus('Report downloaded successfully.', 'success')
  } catch (error) {
    console.error(error)
    setStatus(error.message || 'Failed to download report', 'error')
  }
}

async function triggerEditedSheetDownload() {
  if (!sessionId.value) return
  try {
    setStatus('Exporting edited sheet...', 'info')
    const response = await fetch(`${API_BASE}/export`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sessionId: sessionId.value,
        rows: serializeRows(rows.value),
        columns: columns.value,
      }),
    })
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}))
      throw new Error(detail?.detail || 'Failed to export sheet')
    }
    const blob = await response.blob()
    downloadBlob(blob, `${fileName.value?.replace(/\\.[^.]+$/, '') || 'validation'}-edited.xlsx`)
    setStatus('Edited sheet downloaded successfully.', 'success')
  } catch (error) {
    console.error(error)
    setStatus(error.message || 'Failed to export sheet', 'error')
  }
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

function detectTrailingSpaces() {
  const offenders = []
  rows.value.forEach((row, rowIndex) => {
    Object.entries(row.values).forEach(([column, value]) => {
      if (typeof value !== 'string') return
      const trimmed = value.trim()
      if (!trimmed) return
      if (value !== trimmed) {
        offenders.push({ rowId: row.rowId ?? rowIndex, column })
      }
    })
  })
  if (!offenders.length) {
    setStatus('No trailing spaces detected.', 'success')
    return
  }
  const formatted = offenders
    .slice(0, 5)
    .map((entry) => `Row ${entry.rowId + 1} • ${entry.column}`)
    .join(' | ')
  const suffix = offenders.length > 5 ? ` …and ${offenders.length - 5} more.` : '.'
  setStatus(`Trailing spaces found: ${formatted}${suffix}`, 'error')
  cellWarnings.value = offenders
}

function applyPayload(payload, options = {}) {
  const { resetHistory = false, preserveUI = false } = options
  const previousSelectedColumns = preserveUI ? new Set(selectedColumns.value) : new Set()
  const previousSelectedRows = preserveUI ? new Set(selectedRows.value) : new Set()
  const previousWarnings = preserveUI ? cellWarnings.value.map((warning) => ({ ...warning })) : []
  const previousFilters = preserveUI
    ? Object.fromEntries(Object.entries(columnFilters).map(([key, value]) => [key, new Set(value)]))
    : {}
  const previousFilterSearch = preserveUI ? { ...filterSearchTerms } : {}
  columns.value = (payload.columns || []).map((column) => ({ ...column }))
  rows.value = (payload.rows || []).map((row, index) => ({
    rowId: row.rowId ?? index,
    values: { ...row.values },
  }))
  invalidateColumnValueCache()
  errors.value = payload.errors || []
  duplicateGroups.value = payload.duplicateGroups || []
  if (typeof payload.duplicateGroupCount === 'number') {
    duplicateGroupCount.value = payload.duplicateGroupCount
  } else {
    duplicateGroupCount.value = duplicateGroups.value.length
  }
  clearDuplicateFocus()
  if (preserveUI) {
    const columnNameSet = new Set(columns.value.map((column) => column.name))
    const rowIdSet = new Set(rows.value.map((row) => row.rowId))
    selectedColumns.value = new Set(Array.from(previousSelectedColumns).filter((name) => columnNameSet.has(name)))
    selectedRows.value = new Set(Array.from(previousSelectedRows).filter((rowId) => rowIdSet.has(rowId)))
    lastSelectedIndex.value = -1
    lastSelectedRowIndex.value = -1
    cellWarnings.value = previousWarnings
    Object.keys(columnFilters).forEach((key) => delete columnFilters[key])
    Object.entries(previousFilters).forEach(([key, value]) => {
      if (columnNameSet.has(key)) {
        columnFilters[key] = new Set(value)
      }
    })
    Object.keys(filterSearchTerms).forEach((key) => delete filterSearchTerms[key])
    Object.entries(previousFilterSearch).forEach(([key, value]) => {
      if (columnNameSet.has(key)) {
        filterSearchTerms[key] = value
      }
    })
    Object.keys(filterDrafts).forEach((key) => delete filterDrafts[key])
    filterMenuOpen.value = ''
  } else {
    selectedColumns.value = new Set()
    lastSelectedIndex.value = -1
    selectedRows.value = new Set()
    lastSelectedRowIndex.value = -1
    cellWarnings.value = []
    Object.keys(columnFilters).forEach((key) => delete columnFilters[key])
    Object.keys(filterDrafts).forEach((key) => delete filterDrafts[key])
    Object.keys(filterSearchTerms).forEach((key) => delete filterSearchTerms[key])
    filterMenuOpen.value = ''
  }
  if (resetHistory) {
    recordedSteps.value = []
    isRecording.value = false
    macroMetadata.value = null
  }
  showErrorsOnly.value = false
  if (Array.isArray(payload.sheetNames) && payload.sheetNames.length) {
    sheetNames.value = payload.sheetNames.slice()
  }
  if (typeof payload.sheetName === 'string') {
    sheetName.value = payload.sheetName
  } else if (!sheetName.value && sheetNames.value.length) {
    [sheetName.value] = sheetNames.value
  }
  if (resetHistory) {
    history.past.splice(0, history.past.length)
    history.future.splice(0, history.future.length)
  }
}

function updateCell(rowId, columnName, newValue) {
  const targetRow = rows.value.find((row) => row.rowId === rowId)
  if (!targetRow) return
  const previousValue = targetRow.values[columnName]
  pushCellHistory(rowId, columnName, previousValue, newValue)
  targetRow.values[columnName] = newValue
  dirtyRowIds.value.add(rowId)
  invalidateColumnValueCache(columnName)
  recordStep('update_cell', { rowId, column: columnName, value: newValue })
  queueValidation('cell-edit')
}

function setStatus(message, tone = 'info') {
  statusMessage.value = message
  statusTone.value = tone
}

function normalizeOverrideValue(typeValue) {
  if (!typeValue) return null
  return getBaseType(typeValue)
}

function recordStep(type, payload) {
  if (!isRecording.value || isReplaying.value) return
  if (!macroMetadata.value) {
    macroMetadata.value = {
      workbook: fileName.value || '',
      sheetName: sheetName.value || '',
      columnOrder: columns.value.map((column) => column.name),
      recordedAt: new Date().toISOString(),
      version: 1,
    }
  }
  recordedSteps.value.push({ type, payload })
}

function queueValidation(reason = 'auto', options = {}) {
  const { full = false } = options
  if (!sessionId.value) return
  if (full) {
    forceFullValidation.value = true
  }
  if (validationTimer) {
    clearTimeout(validationTimer)
  }
  validationTimer = setTimeout(() => {
    validationTimer = null
    if (isValidating.value) {
      validationQueuedAfterRun = true
      return
    }
    revalidateData()
  }, VALIDATION_DEBOUNCE_MS)
}

function requestFullValidation() {
  forceFullValidation.value = true
  dirtyRowIds.value = new Set()
}

function snapshotState() {
  return {
    rows: serializeRows(rows.value),
    columns: columns.value.map((column) => ({ ...column })),
    selectedColumns: Array.from(selectedColumns.value),
    selectedRows: Array.from(selectedRows.value),
    columnFilters: Object.fromEntries(
      Object.entries(columnFilters).map(([key, value]) => [key, new Set(value)]),
    ),
    warnings: cellWarnings.value.map((warning) => ({ ...warning })),
    sheetName: sheetName.value,
    sheetNames: sheetNames.value.slice(),
  }
}

function pushSnapshotHistory(beforeState) {
  if (isReplaying.value || !beforeState) return
  pushHistoryEntry({
    kind: 'snapshot',
    before: beforeState,
    after: snapshotState(),
  })
}

function pushCellHistory(rowId, columnName, beforeValue, afterValue) {
  if (isReplaying.value || beforeValue === afterValue) return
  pushHistoryEntry({
    kind: 'cell',
    rowId,
    column: columnName,
    before: beforeValue,
    after: afterValue,
  })
}

function pushHistoryEntry(entry) {
  history.past.push(entry)
  if (history.past.length > history.limit) {
    history.past.shift()
  }
  history.future.splice(0, history.future.length)
}

function restoreState(state) {
  rows.value = state.rows.map((row) => ({ rowId: row.rowId, values: { ...row.values } }))
  columns.value = state.columns.map((column) => ({ ...column }))
  selectedColumns.value = new Set(state.selectedColumns)
  selectedRows.value = new Set(state.selectedRows)
  Object.keys(columnFilters).forEach((key) => delete columnFilters[key])
  Object.entries(state.columnFilters).forEach(([key, value]) => {
    columnFilters[key] = new Set(value)
  })
  lastSelectedIndex.value = -1
  lastSelectedRowIndex.value = -1
  clearDuplicateFocus()
  cellWarnings.value = state.warnings ? state.warnings.map((warning) => ({ ...warning })) : []
  if (state.sheetName) {
    sheetName.value = state.sheetName
  }
  if (Array.isArray(state.sheetNames) && state.sheetNames.length) {
    sheetNames.value = state.sheetNames.slice()
  }
}

function undo() {
  if (!history.past.length) {
    setStatus('Nothing to undo.', 'info')
    return
  }
  const entry = history.past.pop()
  applyHistoryEntry(entry, 'undo')
  history.future.push(entry)
  setStatus('Undid last change.', 'info')
}

function redo() {
  if (!history.future.length) {
    setStatus('Nothing to redo.', 'info')
    return
  }
  const entry = history.future.pop()
  applyHistoryEntry(entry, 'redo')
  history.past.push(entry)
  setStatus('Redid change.', 'info')
}

function applyHistoryEntry(entry, direction) {
  if (!entry) return
  switch (entry.kind) {
    case 'snapshot':
      restoreState(direction === 'undo' ? entry.before : entry.after)
      break
    case 'cell': {
      const targetRow = rows.value.find((row) => row.rowId === entry.rowId)
      if (!targetRow) return
      const nextValue = direction === 'undo' ? entry.before : entry.after
      targetRow.values[entry.column] = nextValue
      dirtyRowIds.value.add(entry.rowId)
      invalidateColumnValueCache(entry.column)
      queueValidation('history')
      break
    }
    default:
      break
  }
}

function getBaseType(typeValue) {
  if (!typeValue) return typeValue
  const option = typeOptionMap[typeValue]
  return option ? option.base || typeValue : typeValue
}

function getTypeLabel(typeValue) {
  if (!typeValue) return 'Auto'
  const option = typeOptionMap[typeValue]
  if (option) return option.label
  return baseTypeLabels[typeValue] || typeValue
}

function serializeRows(sourceRows) {
  return sourceRows.map((row, index) => ({
    rowId: row.rowId ?? index,
    values: { ...row.values },
  }))
}

function cellClass(rowId, columnName) {
  const classes = []
  if (invalidCellMap.value.has(`${rowId}::${columnName}`)) {
    classes.push('cell-invalid')
  }
  if (duplicateRowIds.value.has(rowId)) {
    classes.push('cell-duplicate')
  }
  if (focusedDuplicateGroups.value.length) {
    const group = focusedDuplicateGroups.value.find(
      (entry) => entry.column === columnName && entry.rows.includes(rowId),
    )
    if (group) {
      classes.push(`cell-duplicate-group-${group.colorIndex}`)
    }
  } else if (focusedDuplicateRows.value.has(rowId)) {
    classes.push('cell-duplicate-focus')
  }
  if (selectedColumns.value.has(columnName)) {
    classes.push('cell-selected-column')
  }
  if (cellWarningSet.value.has(`${rowId}::${columnName}`)) {
    classes.push('cell-warning')
  }
  return classes.join(' ')
}

function startColumnRename(columnName) {
  editingColumn.value = columnName
  editingValue.value = columnName
  nextTick(() => {
    headerInputRef.value?.focus()
    headerInputRef.value?.select()
  })
}

function finishColumnRename(submit = true) {
  const original = editingColumn.value
  const nextValue = editingValue.value.trim()
  editingColumn.value = ''
  if (!submit || !original) {
    return
  }
  if (!nextValue || nextValue === original) {
    return
  }
  applyColumnRename(original, nextValue)
}

function applyColumnRename(oldName, newName) {
  const column = columns.value.find((col) => col.name === oldName)
  if (!column) return
  const exists = columns.value.some((col) => col.name === newName && col !== column)
  if (exists) {
    setStatus('A column with that name already exists.', 'error')
    return
  }
  const beforeState = snapshotState()
  column.name = newName
  rows.value = rows.value.map((row) => {
    const value = row.values[oldName]
    const updatedValues = { ...row.values }
    delete updatedValues[oldName]
    updatedValues[newName] = value
    return { ...row, values: updatedValues }
  })
  errors.value = errors.value.map((error) =>
    error.column === oldName ? { ...error, column: newName } : error,
  )
  duplicateGroups.value = duplicateGroups.value.map((group) => [...group])
  if (columnFilters[oldName]) {
    columnFilters[newName] = new Set(columnFilters[oldName])
    delete columnFilters[oldName]
  }
  if (filterDrafts[oldName]) {
    filterDrafts[newName] = new Set(filterDrafts[oldName])
    delete filterDrafts[oldName]
  }
  if (filterSearchTerms[oldName]) {
    filterSearchTerms[newName] = filterSearchTerms[oldName]
    delete filterSearchTerms[oldName]
  }
  if (filterMenuOpen.value === oldName) {
    filterMenuOpen.value = newName
  }
  invalidateColumnValueCache(oldName)
  invalidateColumnValueCache(newName)
  if (selectedColumns.value.has(oldName)) {
    const updatedSelection = new Set(selectedColumns.value)
    updatedSelection.delete(oldName)
    updatedSelection.add(newName)
    selectedColumns.value = updatedSelection
  }
  requestFullValidation()
  queueValidation('rename-column', { full: true })
  pushSnapshotHistory(beforeState)
  recordStep('rename_column', { from: oldName, to: newName })
}

async function deleteColumn(columnName) {
  if (!columns.value.length) return
  const confirmed = window.confirm(`Delete column "${columnName}"?`)
  if (!confirmed) return
  const beforeState = snapshotState()
  columns.value = columns.value.filter((column) => column.name !== columnName)
  rows.value = rows.value.map((row) => {
    const updated = { ...row.values }
    delete updated[columnName]
    return { ...row, values: updated }
  })
  invalidateColumnValueCache()
  errors.value = errors.value.filter((error) => error.column !== columnName)
  if (selectedColumns.value.has(columnName)) {
    const updatedSelection = new Set(selectedColumns.value)
    updatedSelection.delete(columnName)
    selectedColumns.value = updatedSelection
    if (!updatedSelection.size) {
      lastSelectedIndex.value = -1
    }
  }
  requestFullValidation()
  await revalidateData()
  pushSnapshotHistory(beforeState)
  setStatus(`Column "${columnName}" deleted.`, 'success')
}

function clearDuplicateFocus() {
  focusedDuplicateRows.value = new Set()
  focusedDuplicateGroups.value = []
  cellWarnings.value = []
}

function highlightColumnsDuplicates(columnNames) {
  const groups = []
  let groupIndex = 0
  columnNames.forEach((columnName) => {
    const valueMap = new Map()
    rows.value.forEach((row) => {
      const value = row.values[columnName]
      if (value === undefined || value === null) return
      if (typeof value === 'string' && !value.trim()) return
      const key = typeof value === 'string' ? value.trim() : value
      if (!valueMap.has(key)) {
        valueMap.set(key, [])
      }
      valueMap.get(key).push(row.rowId)
    })
    valueMap.forEach((ids) => {
      if (ids.length > 1) {
        groups.push({ column: columnName, rows: ids, colorIndex: groupIndex % 10 })
        groupIndex += 1
      }
    })
  })
  if (!groups.length) {
    clearDuplicateFocus()
    setStatus(`No duplicates found in ${formatColumnList(columnNames)}.`, 'success')
    return
  }
  focusedDuplicateRows.value = new Set(groups.flatMap((group) => group.rows))
  focusedDuplicateGroups.value = groups
}

function selectColumn(columnName, event) {
  profileSync(
    'grid:selectColumn',
    () => {
      if (editingColumn.value) return
      const index = columns.value.findIndex((column) => column.name === columnName)
      if (index === -1) return
      const ctrl = event?.ctrlKey || event?.metaKey
      const shift = event?.shiftKey
      let nextSelection = new Set(selectedColumns.value)
      if (shift && lastSelectedIndex.value !== -1) {
        const start = Math.min(lastSelectedIndex.value, index)
        const end = Math.max(lastSelectedIndex.value, index)
        nextSelection = new Set()
        for (let i = start; i <= end; i += 1) {
          const targetColumn = columns.value[i]
          if (targetColumn) {
            nextSelection.add(targetColumn.name)
          }
        }
      } else if (ctrl) {
        if (nextSelection.has(columnName)) {
          nextSelection.delete(columnName)
        } else {
          nextSelection.add(columnName)
        }
        lastSelectedIndex.value = index
      } else {
        nextSelection = new Set([columnName])
        lastSelectedIndex.value = index
      }
      selectedColumns.value = nextSelection
      if (!nextSelection.size) {
        lastSelectedIndex.value = -1
      }
      if (!ctrl && !shift) {
        clearDuplicateFocus()
      }
      if (!selectedColumns.value.size) {
        clearDuplicateFocus()
      }
    },
    () => ({
      selection: selectedColumns.value.size,
      column: columnName,
    }),
  )
}

function toggleFilterMenu(columnName) {
  if (filterMenuOpen.value === columnName) {
    filterMenuOpen.value = ''
    return
  }
  filterSearchTerms[columnName] = ''
  if (columnFilters[columnName]) {
    filterDrafts[columnName] = new Set(columnFilters[columnName])
  } else {
    filterDrafts[columnName] = new Set(getColumnUniqueValues(columnName))
  }
  filterMenuOpen.value = columnName
}

function invalidateColumnValueCache(columnName = null) {
  if (columnName) {
    delete columnValueCache[columnName]
    return
  }
  Object.keys(columnValueCache).forEach((key) => delete columnValueCache[key])
}

function getColumnUniqueValues(columnName) {
  const search = (filterSearchTerms[columnName] || '').trim().toLowerCase()
  if (!columnValueCache[columnName]) {
    const values = new Set()
    rows.value.forEach((row) => {
      const value = row.values[columnName]
      if (value === undefined || value === null) return
      const text = value.toString()
      values.add(text)
    })
    columnValueCache[columnName] = Array.from(values).sort((a, b) => a.localeCompare(b))
  }
  const cachedValues = columnValueCache[columnName] || []
  if (!search) {
    return cachedValues
  }
  return cachedValues.filter((value) => value.toLowerCase().includes(search))
}

function setFilterSearchTerm(columnName, value) {
  filterSearchTerms[columnName] = value
}

function toggleFilterValue(columnName, value, checked) {
  if (!filterDrafts[columnName]) {
    filterDrafts[columnName] = new Set()
  }
  if (checked) {
    filterDrafts[columnName].add(value)
  } else {
    filterDrafts[columnName].delete(value)
  }
}

function applyFilter(columnName) {
  const draft = getFilterDraft(columnName)
  const values = getColumnUniqueValues(columnName)
  if (!draft.size || draft.size === values.length) {
    delete columnFilters[columnName]
  } else {
    columnFilters[columnName] = new Set(draft)
  }
  delete filterDrafts[columnName]
  filterMenuOpen.value = ''
}

function clearFilter(columnName) {
  delete columnFilters[columnName]
  delete filterDrafts[columnName]
  delete filterSearchTerms[columnName]
  if (filterMenuOpen.value === columnName) {
    filterMenuOpen.value = ''
  }
}

function selectRow(rowId, event) {
  profileSync(
    'grid:selectRow',
    () => {
      const visibleRows = filteredRows.value
      const index = visibleRows.findIndex((row) => row.rowId === rowId)
      if (index === -1) return
      const ctrl = event?.ctrlKey || event?.metaKey
      const shift = event?.shiftKey
      let nextSelection = new Set(selectedRows.value)
      if (shift && lastSelectedRowIndex.value !== -1) {
        const start = Math.min(lastSelectedRowIndex.value, index)
        const end = Math.max(lastSelectedRowIndex.value, index)
        nextSelection = new Set()
        for (let i = start; i <= end; i += 1) {
          const targetRow = visibleRows[i]
          if (targetRow) {
            nextSelection.add(targetRow.rowId)
          }
        }
      } else if (ctrl) {
        if (nextSelection.has(rowId)) {
          nextSelection.delete(rowId)
        } else {
          nextSelection.add(rowId)
        }
        lastSelectedRowIndex.value = index
      } else {
        nextSelection = new Set([rowId])
        lastSelectedRowIndex.value = index
      }
      selectedRows.value = nextSelection
      if (!nextSelection.size) {
        lastSelectedRowIndex.value = -1
      }
    },
    () => ({
      selection: selectedRows.value.size,
      row: rowId,
    }),
  )
}

function ensureColumnSelection() {
  if (!selectedColumns.value.size) {
    setStatus('Select at least one column first.', 'error')
    return false
  }
  return true
}

function getSelectedColumnNames() {
  return Array.from(selectedColumns.value)
}

function formatColumnList(names) {
  if (!names.length) return ''
  if (names.length <= 3) return names.join(', ')
  return `${names.length} columns`
}

function getFilterDraft(columnName) {
  if (!filterDrafts[columnName]) {
    if (columnFilters[columnName]) {
      filterDrafts[columnName] = new Set(columnFilters[columnName])
    } else {
      filterDrafts[columnName] = new Set(getColumnUniqueValues(columnName))
    }
  }
  return filterDrafts[columnName]
}

function isSelectAllChecked(columnName) {
  const values = getColumnUniqueValues(columnName)
  if (!values.length) return true
  const draft = getFilterDraft(columnName)
  return values.every((value) => draft.has(value))
}

function handleSelectAllToggle(columnName, checked) {
  const draft = getFilterDraft(columnName)
  if (checked) {
    getColumnUniqueValues(columnName).forEach((value) => draft.add(value))
  } else {
    draft.clear()
  }
}

async function performColumnDeletion(names, options = {}) {
  const { showStatus = true, resetSelection = true } = options
  if (!Array.isArray(names) || !names.length) return false
  const beforeState = snapshotState()
  const removalSet = new Set(names)
  columns.value = columns.value.filter((column) => !removalSet.has(column.name))
  rows.value = rows.value.map((row) => {
    const updated = { ...row.values }
    names.forEach((name) => {
      delete updated[name]
    })
    return { ...row, values: updated }
  })
  invalidateColumnValueCache()
  errors.value = errors.value.filter((error) => !removalSet.has(error.column))
  if (resetSelection) {
    selectedColumns.value = new Set()
    lastSelectedIndex.value = -1
  }
  clearDuplicateFocus()
  requestFullValidation()
  await revalidateData()
  pushSnapshotHistory(beforeState)
  if (showStatus) {
    setStatus(`Deleted ${formatColumnList(names)}.`, 'success')
  }
  return true
}

async function deleteSelectedColumns() {
  if (!ensureColumnSelection()) return false
  const names = getSelectedColumnNames()
  const confirmed = window.confirm(`Delete the selected column(s)?\n${names.join(', ')}`)
  if (!confirmed) return false
  const success = await performColumnDeletion(names)
  if (success) {
    recordStep('delete_columns', { columns: names })
  }
  return true
}

async function performRowDeletion(rowIds, options = {}) {
  const { showStatus = true, resetSelection = true } = options
  if (!Array.isArray(rowIds) || !rowIds.length) return false
  const beforeState = snapshotState()
  const removalSet = new Set(rowIds)
  const remaining = rows.value.filter((row) => !removalSet.has(row.rowId))
  rows.value = remaining.map((row, index) => ({
    rowId: index,
    values: { ...row.values },
  }))
  invalidateColumnValueCache()
  if (resetSelection) {
    selectedRows.value = new Set()
    lastSelectedRowIndex.value = -1
  }
  requestFullValidation()
  await revalidateData()
  pushSnapshotHistory(beforeState)
  if (showStatus) {
    setStatus(
      rowIds.length === 1 ? `Deleted row ${rowIds[0] + 1}.` : `Deleted ${rowIds.length} rows.`,
      'success',
    )
  }
  return true
}

async function deleteSelectedRows() {
  if (!selectedRows.value.size) return false
  const rowIds = Array.from(selectedRows.value).sort((a, b) => a - b)
  const confirmed =
    rowIds.length === 1
      ? window.confirm(`Delete row ${rowIds[0] + 1}?`)
      : window.confirm(`Delete ${rowIds.length} selected rows?`)
  if (!confirmed) return false
  const success = await performRowDeletion(rowIds)
  if (success) {
    recordStep('delete_rows', { rowIds })
  }
  return true
}

function toggleErrorFilter() {
  if (!errors.value.length) return
  showErrorsOnly.value = !showErrorsOnly.value
  setStatus(
    showErrorsOnly.value ? 'Showing only rows with errors.' : 'Showing all rows.',
    'info',
  )
}

function checkSelectedColumnsDuplicates() {
  if (!ensureColumnSelection()) return
  highlightColumnsDuplicates(getSelectedColumnNames())
}

async function deleteSelection() {
  if (await deleteSelectedRows()) return
  if (await deleteSelectedColumns()) return
  setStatus('Select at least one column or row first.', 'error')
}

async function applyToSelectedColumns(transform, messageTemplate, targetColumns = null) {
  let names = []
  if (targetColumns && targetColumns.length) {
    names = targetColumns
  } else {
    if (!ensureColumnSelection()) return null
    names = getSelectedColumnNames()
  }
  const beforeState = snapshotState()
  rows.value = rows.value.map((row) => {
    const updated = { ...row.values }
    names.forEach((name) => {
      updated[name] = transform(updated[name], name)
    })
    return { ...row, values: updated }
  })
  names.forEach((name) => invalidateColumnValueCache(name))
  requestFullValidation()
  await revalidateData()
  pushSnapshotHistory(beforeState)
  setStatus(messageTemplate.replace('{columns}', formatColumnList(names)), 'success')
  return names
}

function isColumnSelected(columnName) {
  return selectedColumns.value.has(columnName)
}

function isRowSelected(rowId) {
  return selectedRows.value.has(rowId)
}

function setSelectedColumnsType(type) {
  if (!ensureColumnSelection()) return null
  const names = getSelectedColumnNames()
  const beforeState = snapshotState()
  names.forEach((name) => {
    const column = columns.value.find((col) => col.name === name)
    if (column) {
      column.overrideType = type
    }
  })
  pushSnapshotHistory(beforeState)
  return names
}

async function handleRibbonTypeChange(event) {
  const value = event.target.value
  event.target.value = ''
  if (!value) return
  const normalized = value === 'auto' ? null : normalizeOverrideValue(value)
  await profileAsync(
    'ribbon:setType',
    async () => {
      const names = setSelectedColumnsType(normalized)
      if (!names) return
      requestFullValidation()
      await revalidateData()
      if (normalized) {
        setStatus(`Set ${formatColumnList(names)} to ${getTypeLabel(normalized)}.`, 'info')
      } else {
        setStatus(`Reverted ${formatColumnList(names)} to auto detection.`, 'info')
      }
      recordStep('set_column_type', {
        columns: names,
        overrideType: normalized,
        selection: value,
      })
    },
    () => ({
      selection: selectedColumns.value.size,
      type: value,
    }),
  )
}

async function handleFormatChange(event) {
  const value = event.target.value
  event.target.value = ''
  if (!value) return
  await profileAsync(
    'ribbon:format',
    async () => {
      const formatters = {
        lowercase: (text) => text.toLowerCase(),
        uppercase: (text) => text.toUpperCase(),
        capitalise: (text) =>
          text
            .toLowerCase()
            .split(' ')
            .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
            .join(' '),
        trim: (text) => text.trim(),
      }
      const formatter = formatters[value]
      if (!formatter) return
      const names = await applyToSelectedColumns(
        (cell) => (typeof cell === 'string' ? formatter(cell) : cell),
        `Applied ${formatLabels[value] || value} format to {columns}.`,
      )
      if (names && names.length) {
        recordStep('format_columns', { columns: names, format: value, selection: value })
      }
    },
    () => ({
      selection: selectedColumns.value.size,
      format: value,
    }),
  )
}

function startRecording() {
  if (!datasetLoaded.value) {
    setStatus('Upload a workbook and select the correct sheet before recording.', 'error')
    return
  }
  recordedSteps.value = []
  macroMetadata.value = {
    workbook: fileName.value || '',
    sheetName: sheetName.value || '',
    columnOrder: columns.value.map((column) => column.name),
    recordedAt: new Date().toISOString(),
    version: 1,
  }
  isRecording.value = true
  setStatus(
    `Macro recording started for ${macroMetadata.value.sheetName || 'current sheet'}.`,
    'info',
  )
}

function stopRecording() {
  if (!isRecording.value) return
  isRecording.value = false
  setStatus('Macro recording stopped. Download the steps to reuse them.', 'info')
}

function downloadMacro() {
  if (!hasRecordedSteps.value) {
    setStatus('Record at least one step before downloading.', 'error')
    return
  }
  const envelope = {
    version: 1,
    workbook: macroMetadata.value?.workbook || fileName.value || '',
    sheetName: macroMetadata.value?.sheetName || sheetName.value || '',
    columnOrder: macroMetadata.value?.columnOrder || columns.value.map((column) => column.name),
    recordedAt: macroMetadata.value?.recordedAt || new Date().toISOString(),
    steps: recordedSteps.value,
  }
  const payload = JSON.stringify(envelope, null, 2)
  const blob = new Blob([payload], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  const base = (fileName.value || 'cleaning-macro').replace(/\.[^.]+$/, '')
  link.href = url
  link.download = `${base}-macro.json`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
  setStatus('Downloaded macro steps.', 'success')
}

async function handleMacroUpload(event) {
  const [file] = event.target.files || []
  if (!file) return
  try {
    const text = await file.text()
    const macroPayload = JSON.parse(text)
    await runMacro(macroPayload)
  } catch (error) {
    console.error(error)
    setStatus('Unable to read macro file. Please upload a valid JSON export.', 'error')
  } finally {
    event.target.value = ''
  }
}

async function runMacro(payload) {
  if (!datasetLoaded.value) {
    setStatus('Upload the workbook you want to clean before running a macro.', 'error')
    return
  }
  let steps = payload
  let metadata = null
  if (!Array.isArray(payload)) {
    metadata = {
      workbook: payload.workbook || payload.fileName || '',
      sheetName: payload.sheetName || '',
      columnOrder: Array.isArray(payload.columnOrder) ? payload.columnOrder : null,
    }
    steps = payload.steps
  }
  if (!Array.isArray(steps) || !steps.length) {
    setStatus('Macro file is empty.', 'error')
    return
  }
  if (metadata) {
    if (metadata.workbook && fileName.value && metadata.workbook !== fileName.value) {
      setStatus(
        `Macro recorded for workbook "${metadata.workbook}". Upload that file to replay the macro.`,
        'error',
      )
      return
    }
    if (metadata.sheetName && metadata.sheetName !== sheetName.value) {
      setStatus(`Macro recorded on sheet "${metadata.sheetName}". Switch to that tab first.`, 'error')
      return
    }
    if (metadata.columnOrder && !columnOrderMatches(metadata.columnOrder)) {
      setStatus('Column layout changed since recording. Re-record the macro.', 'error')
      return
    }
  }
  if (isRecording.value) {
    isRecording.value = false
  }
  isReplaying.value = true
  setStatus('Running macro steps...', 'info')
  try {
    for (const step of steps) {
      // eslint-disable-next-line no-await-in-loop
      await applyMacroStep(step)
    }
    setStatus('Macro applied successfully.', 'success')
  } catch (error) {
    console.error(error)
    setStatus(error?.message || 'Macro playback failed.', 'error')
  } finally {
    isReplaying.value = false
  }
}

async function applyMacroStep(step) {
  if (!step || !step.type) {
    throw new Error('Encountered an invalid macro step.')
  }
  const payload = step.payload || {}
  switch (step.type) {
    case 'update_cell':
      if (typeof payload.rowId === 'number' && payload.column) {
        updateCell(payload.rowId, payload.column, payload.value)
      }
      break
    case 'set_column_type':
      await applyColumnTypeMacro(payload)
      break
    case 'format_columns':
      await applyFormatMacro(payload)
      break
    case 'rename_column':
      applyColumnRenameMacro(payload)
      break
    case 'delete_rows':
      await performRowDeletion(payload.rowIds, { showStatus: false, resetSelection: false })
      break
    case 'delete_columns':
      await performColumnDeletion(payload.columns, { showStatus: false, resetSelection: false })
      break
    default:
      throw new Error(`Unknown macro step: ${step.type}`)
  }
}

async function applyColumnTypeMacro(payload) {
  const { columns: columnNames, overrideType } = payload || {}
  if (!Array.isArray(columnNames) || !columnNames.length) return
  const normalized = normalizeOverrideValue(overrideType)
  const beforeState = snapshotState()
  columnNames.forEach((name) => {
    const column = columns.value.find((col) => col.name === name)
    if (column) {
      column.overrideType = normalized ?? null
    }
  })
  requestFullValidation()
  await revalidateData()
  pushSnapshotHistory(beforeState)
}

async function applyFormatMacro(payload) {
  const { columns: columnNames, format } = payload || {}
  if (!Array.isArray(columnNames) || !columnNames.length || !format) return
  const formatters = {
    lowercase: (text) => text.toLowerCase(),
    uppercase: (text) => text.toUpperCase(),
    capitalise: (text) =>
      text
        .toLowerCase()
        .split(' ')
        .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
        .join(' '),
    trim: (text) => text.trim(),
  }
  const formatter = formatters[format]
  if (!formatter) return
  await applyToSelectedColumns(
    (cell) => (typeof cell === 'string' ? formatter(cell) : cell),
    `Applied ${formatLabels[format] || format} format to {columns}.`,
    columnNames,
  )
}

function applyColumnRenameMacro(payload) {
  const { from, to } = payload || {}
  if (!from || !to || from === to) return
  const column = columns.value.find((col) => col.name === from)
  if (!column) return
  applyColumnRename(from, to)
}

function columnOrderMatches(order) {
  if (!Array.isArray(order) || !order.length) return true
  const currentOrder = columns.value.map((column) => column.name)
  if (order.length !== currentOrder.length) return false
  return order.every((name, index) => name === currentOrder[index])
}
</script>

<template>
  <div class="page">
    <header class="page-header glass-panel">
  <div>
        <h1>Upload, validate, and fix your spreadsheets in one place.</h1>
      </div>
      <div class="stats">
        <div class="stat">
          <span>{{ stats.rows }}</span>
          <label>rows</label>
        </div>
        <div class="stat">
          <span>{{ stats.columns }}</span>
          <label>columns</label>
        </div>
        <div class="stat">
          <span>{{ stats.errors }}</span>
          <label>errors</label>
        </div>
        <div class="stat">
          <span>{{ stats.duplicates }}</span>
          <label>dup groups</label>
        </div>
      </div>
    </header>

    <UploadZone
      :drag-active="dragActive"
      :handlers="uploadZoneHandlers"
      :is-uploading="isUploading"
      :file-name="fileName"
      :sheet-names="sheetNames"
      :sheet-name="sheetName"
      :has-session="hasSession"
      :file-input-ref="assignFileInputRef"
      @open-dialog="openFileDialog"
      @file-change="handleFileInput"
      @sheet-change="handleSheetChange"
    />

    <section v-if="datasetLoaded" class="layout">
      <div class="grid-panel glass-panel">
        <StatusPanel
          :status-message="statusMessage"
          :status-tone="statusTone"
          :has-session="!!sessionId"
          @download-report="triggerReportDownload"
          @export-edited="triggerEditedSheetDownload"
        />
        <RibbonTools
          :type-options="typeOptions"
          :has-selected-columns="hasSelectedColumns"
          :has-selected-rows="hasSelectedRows"
          :can-undo="canUndo"
          :can-redo="canRedo"
          :show-errors-only="showErrorsOnly"
          :errors-length="errors.length"
          :selected-column-label="selectedColumnLabel"
          :can-detect-trailing="!!sessionId"
          @undo="undo"
          @redo="redo"
          @type-change="handleRibbonTypeChange"
          @format-change="handleFormatChange"
          @check-duplicates="checkSelectedColumnsDuplicates"
          @detect-trailing="detectTrailingSpaces"
          @toggle-errors="toggleErrorFilter"
          @delete-selection="deleteSelection"
        />
        <MacroControls
          :is-recording="isRecording"
          :dataset-loaded="datasetLoaded"
          :recorded-steps-length="recordedSteps.length"
          :has-recorded-steps="hasRecordedSteps"
          @start="startRecording"
          @stop="stopRecording"
          @download="downloadMacro"
          @upload="handleMacroUpload"
        />
        <GridWindow
          :columns="columns"
          :filtered-rows="filteredRows"
          :duplicate-row-ids="duplicateRowIds"
          :focused-duplicate-rows="focusedDuplicateRows"
          :is-row-selected="isRowSelected"
          :is-column-selected="isColumnSelected"
          :select-row="selectRow"
          :select-column="selectColumn"
          :editing-column="editingColumn"
          :editing-value="editingValue"
          :assign-header-input-ref="assignHeaderInputRef"
          :update-editing-value="updateEditingValue"
          :start-column-rename="startColumnRename"
          :finish-column-rename="finishColumnRename"
          :get-type-label="getTypeLabel"
          :filter-menu-open="filterMenuOpen"
          :toggle-filter-menu="toggleFilterMenu"
          :filter-search-terms="filterSearchTerms"
          :set-filter-search-term="setFilterSearchTerm"
          :get-filter-draft="getFilterDraft"
          :get-column-unique-values="getColumnUniqueValues"
          :is-select-all-checked="isSelectAllChecked"
          :handle-select-all-toggle="handleSelectAllToggle"
          :toggle-filter-value="toggleFilterValue"
          :apply-filter="applyFilter"
          :clear-filter="clearFilter"
          :cell-class="cellClass"
          :update-cell="updateCell"
        />
      </div>
    </section>
  </div>
</template>
