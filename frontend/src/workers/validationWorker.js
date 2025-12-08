const cloneRows = (rows = []) =>
  rows.map((row, index) => ({
    rowId: typeof row?.rowId === 'number' ? row.rowId : index,
    values: { ...(row?.values || {}) },
  }))

const cloneColumns = (columns = []) => columns.map((column) => ({ ...(column || {}) }))

self.onmessage = (event) => {
  const { id, action, rows, columns, sanitized } = event.data || {}
  if (action !== 'buildPayload') {
    return
  }
  const payload = sanitized
    ? { rows, columns }
    : {
        rows: cloneRows(rows),
        columns: cloneColumns(columns),
      }
  self.postMessage({ id, payload })
}

