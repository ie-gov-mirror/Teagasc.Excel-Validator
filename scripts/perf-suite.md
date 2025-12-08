# Performance Stress Suite

This lightweight suite outlines how we capture repeatable timings for large workbooks after the virtualization + worker upgrades.

## 1. Generate a synthetic workbook

```bash
python scripts/synthetic_workbook.py --rows 2000 --columns 150 --output artifacts/stress-2k.xlsx
```

The script mixes integers, floats, strings, and ISO dates so the validator exercises every code path. Generate multiple sizes (e.g. 500×50, 2000×150) when comparing builds.

## 2. Test matrix

| Scenario | Target | Steps | Metrics |
| --- | --- | --- | --- |
| Initial upload | Backend `/api/upload` | Upload the workbook, capture FastAPI log timings + Chrome Performance profile | Upload duration, payload size |
| Ribbon actions | Frontend | Select 3 columns → set data type → apply format | FPS drop, duration shown in console `[perf]` logs |
| Cell editing burst | Frontend | Edit 10 consecutive cells, pause 2s | Debounced validation duration, worker postMessage cost |
| Macro replay | Frontend/backend | Record format/delete steps, replay on large sheet | Replay duration, server `/api/validate` timing |

## 3. Instrumentation tips

- Enable Chrome Performance panel recording, then interact with the ribbon to verify only ~40 visible rows render (virtual grid).
- Watch the devtools console: the new `[perf]` markers log timings for upload, revalidate, and ribbon actions.
- Backend logs now show `upload`, `validate`, `switch_sheet`, and `report:*` timings with payload sizes so regressions surface immediately.

## 4. Success criteria

- Upload (2k × 150) completes in < 4 s on dev hardware with compressed responses.
- Revalidate after a cell edit stays < 900 ms thanks to the web worker + debounced queue.
- Undo/redo of manual edits never stalls the UI (diff-based history keeps memory steady).

Document results in `artifacts/perf-runs.md` (gitignored) so we can compare across commits.

