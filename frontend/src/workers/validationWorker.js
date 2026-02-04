const cloneRows = (rows = []) =>
  rows.map((row, index) => ({
    rowId: typeof row?.rowId === 'number' ? row.rowId : index,
    values: { ...(row?.values || {}) },
  }))

const cloneColumns = (columns = []) => columns.map((column) => ({ ...(column || {}) }))

self.onmessage = (event) => {
  const { id, action, rows, columns, dirtyRowIds, forceFull } = event.data || {}
  if (action !== 'buildPayload') {
    return
  }
  const payload = {
    rows: [],
    rowsDelta: [],
    columns: cloneColumns(columns),
  }
  const dirtySet = new Set(dirtyRowIds || [])
  if (forceFull || !dirtySet.size) {
    payload.rows = cloneRows(rows)
  } else {
    const selected = rows.filter((row, index) => dirtySet.has(typeof row?.rowId === 'number' ? row.rowId : index))
    payload.rowsDelta = cloneRows(selected)
  }
  self.postMessage({ id, payload })
}

