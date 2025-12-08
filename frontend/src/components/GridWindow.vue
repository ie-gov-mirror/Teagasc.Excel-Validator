<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  columns: { type: Array, default: () => [] },
  filteredRows: { type: Array, default: () => [] },
  duplicateRowIds: { type: Object, default: () => new Set() },
  focusedDuplicateRows: { type: Object, default: () => new Set() },
  isRowSelected: { type: Function, default: () => false },
  isColumnSelected: { type: Function, default: () => false },
  selectRow: { type: Function, default: () => {} },
  selectColumn: { type: Function, default: () => {} },
  editingColumn: { type: String, default: '' },
  editingValue: { type: String, default: '' },
  assignHeaderInputRef: { type: Function, default: () => {} },
  updateEditingValue: { type: Function, default: () => {} },
  startColumnRename: { type: Function, default: () => {} },
  finishColumnRename: { type: Function, default: () => {} },
  getTypeLabel: { type: Function, default: () => '' },
  filterMenuOpen: { type: String, default: '' },
  toggleFilterMenu: { type: Function, default: () => {} },
  filterSearchTerms: { type: Object, default: () => ({}) },
  setFilterSearchTerm: { type: Function, default: () => {} },
  getFilterDraft: { type: Function, default: () => new Set() },
  getColumnUniqueValues: { type: Function, default: () => [] },
  isSelectAllChecked: { type: Function, default: () => true },
  handleSelectAllToggle: { type: Function, default: () => {} },
  toggleFilterValue: { type: Function, default: () => {} },
  applyFilter: { type: Function, default: () => {} },
  clearFilter: { type: Function, default: () => {} },
  cellClass: { type: Function, default: () => '' },
  updateCell: { type: Function, default: () => {} },
})

const scrollContainerRef = ref(null)
const rowHeight = ref(44)
const scrollTop = ref(0)
const viewportHeight = ref(0)
const resizeObserver = ref(null)
const overscan = 5

const totalRows = computed(() => props.filteredRows.length)
const baseVisibleCount = computed(() => {
  if (!viewportHeight.value || !rowHeight.value) {
    return 50
  }
  return Math.ceil(viewportHeight.value / rowHeight.value)
})
const startIndex = computed(() => {
  const index = Math.floor(scrollTop.value / rowHeight.value) - overscan
  return Math.max(0, index)
})
const endIndex = computed(() => {
  const count = baseVisibleCount.value + overscan * 2
  return Math.min(totalRows.value, startIndex.value + count)
})
const visibleRows = computed(() => props.filteredRows.slice(startIndex.value, endIndex.value))
const topPadding = computed(() => startIndex.value * rowHeight.value)
const bottomPadding = computed(() => Math.max(totalRows.value - endIndex.value, 0) * rowHeight.value)
const columnSpan = computed(() => (props.columns.length ? props.columns.length + 1 : 1))

function handleScroll() {
  if (!scrollContainerRef.value) return
  scrollTop.value = scrollContainerRef.value.scrollTop
}

function updateViewport() {
  viewportHeight.value = scrollContainerRef.value?.clientHeight || 0
}

function measureRowHeight() {
  nextTick(() => {
    const rowEl = scrollContainerRef.value?.querySelector('tbody tr[data-row]')
    if (!rowEl) return
    const height = rowEl.getBoundingClientRect().height
    if (height > 0) {
      rowHeight.value = height
    }
  })
}

function observeResize() {
  if (typeof ResizeObserver === 'undefined' || !scrollContainerRef.value) {
    window.addEventListener('resize', updateViewport)
    return
  }
  resizeObserver.value = new ResizeObserver(() => {
    updateViewport()
    measureRowHeight()
  })
  resizeObserver.value.observe(scrollContainerRef.value)
}

function disconnectResize() {
  if (resizeObserver.value) {
    resizeObserver.value.disconnect()
    resizeObserver.value = null
  } else {
    window.removeEventListener('resize', updateViewport)
  }
}

watch(
  () => props.filteredRows.length,
  () => {
    scrollTop.value = 0
    if (scrollContainerRef.value) {
      scrollContainerRef.value.scrollTop = 0
    }
    updateViewport()
    measureRowHeight()
  },
)

watch(
  () => props.columns.length,
  () => {
    measureRowHeight()
  },
)

onMounted(() => {
  updateViewport()
  measureRowHeight()
  observeResize()
})

onBeforeUnmount(() => {
  disconnectResize()
})
</script>

<template>
  <div class="grid-window">
    <div class="grid-window__body">
      <div ref="scrollContainerRef" class="table-wrapper grid-window__scroll" @scroll="handleScroll">
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th
                v-for="column in columns"
                :key="column.name"
                :class="{ 'column-selected': isColumnSelected(column.name) }"
                @click="selectColumn(column.name, $event)"
              >
                <div class="header-cell">
                  <div class="header-cell__titles">
                    <template v-if="editingColumn === column.name">
                      <input
                        :ref="assignHeaderInputRef"
                        :value="editingValue"
                        class="header-input"
                        type="text"
                        @click.stop
                        @input="updateEditingValue($event.target.value)"
                        @blur="finishColumnRename(true)"
                        @keydown.enter.prevent="finishColumnRename(true)"
                        @keydown.esc.prevent="finishColumnRename(false)"
                      />
                    </template>
                    <template v-else>
                      <span
                        class="header-cell__title"
                        :class="{ 'header-cell__title--selected': isColumnSelected(column.name) }"
                        @dblclick.stop="startColumnRename(column.name)"
                      >
                        {{ column.name }}
                      </span>
                    </template>
                    <small>Type: {{ getTypeLabel(column.overrideType || column.detectedType) }}</small>
                  </div>
                  <button class="header-filter" type="button" title="Filter column" @click.stop="toggleFilterMenu(column.name)">
                    ▾
                  </button>
                  <div v-if="filterMenuOpen === column.name" class="filter-popover">
                    <div class="filter-search">
                      <input
                        class="filter-input"
                        type="text"
                        placeholder="Search values"
                        :value="filterSearchTerms[column.name] || ''"
                        @input="setFilterSearchTerm(column.name, $event.target.value)"
                      />
                      <button class="filter-clear" type="button" @click.stop="setFilterSearchTerm(column.name, '')">
                        ×
                      </button>
                    </div>
                    <div class="filter-values">
                      <div class="filter-values-inner">
                        <label class="filter-value filter-select-all">
                          <input
                            type="checkbox"
                            :checked="isSelectAllChecked(column.name)"
                            @change="handleSelectAllToggle(column.name, $event.target.checked)"
                          />
                          <span>Select all</span>
                        </label>
                        <label
                          v-for="value in getColumnUniqueValues(column.name)"
                          :key="value"
                          class="filter-value"
                        >
                          <input
                            type="checkbox"
                            :checked="getFilterDraft(column.name).has(value)"
                            @change="toggleFilterValue(column.name, value, $event.target.checked)"
                          />
                          <span>{{ value }}</span>
                        </label>
                      </div>
                    </div>
                    <div class="filter-actions">
                      <button class="filter-apply" type="button" @click.stop="applyFilter(column.name)">
                        Apply
                      </button>
                      <button class="filter-clear" type="button" @click.stop="clearFilter(column.name)">
                        Clear
                      </button>
                    </div>
                  </div>
                </div>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="topPadding > 0" class="virtual-spacer">
              <td :colspan="columnSpan" :style="{ height: `${topPadding}px` }"></td>
            </tr>
            <tr
              v-for="row in visibleRows"
              :key="row.rowId"
              data-row="true"
              :class="{
                'row-duplicate': duplicateRowIds.has(row.rowId),
                'row-focus': focusedDuplicateRows.has(row.rowId),
                'row-selected': isRowSelected(row.rowId),
              }"
            >
              <td class="index" :class="{ 'index-selected': isRowSelected(row.rowId) }" @click="selectRow(row.rowId, $event)">
                <span>{{ row.rowId + 1 }}</span>
              </td>
              <td v-for="column in columns" :key="column.name">
                <input
                  class="cell-input"
                  :class="cellClass(row.rowId, column.name)"
                  :value="row.values[column.name] ?? ''"
                  type="text"
                  @input="updateCell(row.rowId, column.name, $event.target.value)"
                />
              </td>
            </tr>
            <tr v-if="bottomPadding > 0" class="virtual-spacer">
              <td :colspan="columnSpan" :style="{ height: `${bottomPadding}px` }"></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

