let workerInstance = null
let messageId = 0
const pending = new Map()

const cloneRows = (rows = []) =>
  rows.map((row, index) => ({
    rowId: typeof row?.rowId === 'number' ? row.rowId : index,
    values: { ...(row?.values || {}) },
  }))

const cloneColumns = (columns = []) => columns.map((column) => ({ ...(column || {}) }))

function ensureWorker() {
  if (workerInstance || typeof window === 'undefined' || typeof Worker === 'undefined') {
    return workerInstance
  }
  workerInstance = new Worker(new URL('./validationWorker.js', import.meta.url), {
    type: 'module',
  })
  workerInstance.addEventListener('message', handleMessage)
  workerInstance.addEventListener('error', handleError)
  workerInstance.addEventListener('messageerror', handleError)
  return workerInstance
}

function handleMessage(event) {
  const { id, payload } = event.data || {}
  if (!pending.has(id)) return
  const { resolve } = pending.get(id)
  pending.delete(id)
  resolve(payload)
}

function handleError(error) {
  pending.forEach(({ reject }) => reject(error))
  pending.clear()
  if (workerInstance) {
    workerInstance.terminate()
    workerInstance = null
  }
}

function buildPayloadSync(rows, columns, dirtyRowIds, forceFull) {
  const payload = {
    rows: [],
    rowsDelta: [],
    columns: cloneColumns(columns),
  }
  if (forceFull || !dirtyRowIds.length) {
    payload.rows = cloneRows(rows)
  } else {
    const dirtySet = new Set(dirtyRowIds)
    const selected = rows.filter((row, index) => dirtySet.has(typeof row?.rowId === 'number' ? row.rowId : index))
    payload.rowsDelta = cloneRows(selected)
  }
  return payload
}

export function buildValidationPayload(rows, columns, options = {}) {
  const dirtyRowIds = Array.from(options.dirtyRowIds || [])
  const forceFull = !!options.forceFull
  const worker = ensureWorker()
  if (!worker) {
    return Promise.resolve(buildPayloadSync(rows, columns, dirtyRowIds, forceFull))
  }
  return new Promise((resolve, reject) => {
    const id = ++messageId
    pending.set(id, { resolve, reject })
    try {
      worker.postMessage({
        id,
        action: 'buildPayload',
        rows,
        columns,
        dirtyRowIds,
        forceFull,
      })
    } catch (error) {
      pending.delete(id)
        if (import.meta?.env?.DEV) {
          // eslint-disable-next-line no-console
          console.warn('[worker] Falling back after postMessage failure', error)
        }
      resolve(buildPayloadSync(rows, columns, dirtyRowIds, forceFull))
    }
  })
}

