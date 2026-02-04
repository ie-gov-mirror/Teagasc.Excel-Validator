# Excel Checker MVP

Browser-based spreadsheet validator that lets analysts upload Excel workbooks, auto-detect column data types, highlight invalid cells, resolve duplicate rows, and export a focused error report. Session data is stored server-side with a TTL; refreshing the page clears the client state while the server cache expires automatically.

## Tech Stack

- **Frontend:** Vue 3 + Vite (modern glassmorphism-inspired UI, inline grid editing, column override controls)
- **Backend:** FastAPI + Pandas + OpenPyXL for type inference, validation, and Excel export

## Getting Started

### Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate  # Windows PowerShell
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
npm run dev -- --host
```

Vite proxies `/api/*` calls to `http://localhost:8000`, so keep the FastAPI server running while developing the UI.
> **Node requirement:** Vite 7 now expects Node.js 20.19+ (or 22.12+). Upgrade Node if you see the warning during `npm run build`.

## Docker Deployment

For an on-prem or self-hosted setup you can run both services through Docker:

```bash
# from the project root
docker compose build
docker compose up -d
```

- The **frontend** is served by Nginx on [http://localhost:5173](http://localhost:5173) and automatically proxies `/api/*` requests to the backend container.
- The **backend** FastAPI service listens on container port `8000`, exposed on `http://localhost:9533`.
- To customize the API base path during the frontend image build, pass `--build-arg VITE_API_BASE=<value>` to the `docker compose build` command.
- Resource reservations/limits are included in `docker-compose.yml` to guarantee the backend gets at least 2 vCPUs/2 GB RAM (up to 4/4 GB) and the frontend gets 1 vCPU/1 GB (up to 2/2 GB). Adjust those values if your on-prem host has different capacity.

Stop the stack with `docker compose down`. Sessions are cached server-side with a TTL; restart behavior depends on whether you persist `/app/data` with a volume.

## On-Prem Nginx Deployment (Linux)

Use this path if your server already runs Nginx and you want a systemd-managed API plus static frontend assets.

1. Install system dependencies (Python 3.11+, Node.js 20.19+ or 22.12+, and Nginx).
2. Clone and build:
   ```bash
   git clone <repo-url> /opt/excel-checker
   cd /opt/excel-checker/backend
   python -m venv .venv
   . .venv/bin/activate
   pip install -r requirements.txt
   cd /opt/excel-checker/frontend
   npm install
   npm run build
   sudo mkdir -p /var/www/excel-checker
   sudo rsync -a dist/ /var/www/excel-checker/
   ```
3. Configure backend environment:
   ```bash
   sudo mkdir -p /etc/excel-checker
   sudo cp /opt/excel-checker/deploy/backend.env.example /etc/excel-checker/backend.env
   sudo nano /etc/excel-checker/backend.env
   ```
4. Install and start the systemd service:
   ```bash
   sudo cp /opt/excel-checker/deploy/systemd/excel-checker-backend.service /etc/systemd/system/
   sudo useradd --system --home /opt/excel-checker --shell /usr/sbin/nologin excel-checker || true
   sudo systemctl daemon-reload
   sudo systemctl enable --now excel-checker-backend
   ```
5. Configure Nginx:
   ```bash
   sudo cp /opt/excel-checker/deploy/nginx/excel-checker.conf /etc/nginx/sites-available/excel-checker.conf
   sudo ln -sf /etc/nginx/sites-available/excel-checker.conf /etc/nginx/sites-enabled/excel-checker.conf
   sudo nginx -t
   sudo systemctl reload nginx
   ```
6. Verify: open `http://<server-host>` and confirm uploads + validation work.

## Core Features

1. **Excel ingestion:** Upload `.xls/.xlsx/.xlsm/.csv` files. Columns are auto-detected as string, integer, float, boolean, or date.
2. **Validation & fixing:** Invalid cells are highlighted in red, duplicates in purple. Edit values inline, override column data types, and re-run validation without re-uploading.
3. **Duplicate management:** Duplicate row groups are listed with one-click removal (keeps the first row and deletes the rest, re-validating afterward).
4. **Reporting:** Download a fresh Excel workbook with two extra tabs (`Errors`, `Duplicates`) summarizing every issue.
5. **Formatting tools:** Ribbon controls cover type overrides, casing fixes, duplicate detection, trailing-space detection, and row/column deletion with multi-select support.
6. **Macro recorder:** Capture every cleaning action (edits, renames, type overrides, deletions, formatting) as a JSON macro tied to a specific workbook + sheet, download it, and replay it later to automate weekly refreshes safely.

## Performance Tuning

- **Virtualized grid:** The main table now renders ~40 visible rows instead of every cell, keeping scroll + selection snappy even for 2k×150 sheets.
- **Debounced validation + worker offload:** Serializing the grid for `/api/validate` happens inside a web worker and is deferred while you keep typing, then flushed a few hundred milliseconds after you pause.
- **Diff-based history:** Manual edits no longer snapshot the entire workbook—undo/redo stores only the edited cell diff, so memory stays flat.
- **Compressed payloads:** FastAPI responds with `ORJSONResponse` + gzip and drops massive duplicate-group payloads unless you really need them (you can still compute scoped duplicates from the ribbon).

## Stress Testing

1. Generate a workbook sized for your scenario:
   ```bash
   python scripts/synthetic_workbook.py --rows 2000 --columns 150 --output artifacts/stress-2k.xlsx
   ```
2. Follow the scenarios in [`scripts/perf-suite.md`](scripts/perf-suite.md) to profile upload, ribbon actions, manual edits, and macro replay using the new console perf markers plus backend timing logs.
3. Record findings in `artifacts/perf-runs.md` (gitignored) so we can compare commits over time.

## API Overview

| Endpoint | Method | Description |
| --- | --- | --- |
| `/api/upload` | `POST` (multipart) | Accepts file upload, detects types, validates, returns session + grid payload. |
| `/api/validate` | `POST` | Re-validates with edited rows or manual column type overrides. |
| `/api/duplicates/remove` | `POST` | Removes given row IDs (keeps the first one in each selected group) and re-validates. |
| `/api/report/{sessionId}` | `GET` | Streams an Excel report with invalid cells highlighted and summaries. |

Session data is stored in memory and (by default) persisted to disk with a TTL. Tune `SESSION_TTL_SECONDS`, `SESSION_STORE_MODE`, and `SESSION_STORE_DIR` via environment variables.

## Testing

Backend validation helpers include lightweight pytest coverage:

```bash
cd backend
pytest
```

## Manual QA Checklist

- Upload a sample file, confirm detected types match expectation.
- Edit a cell to violate the inferred type, run **Revalidate**, ensure the cell turns red.
- Override a column type (e.g., force boolean) and re-validate to see recalculated errors.
- Use the duplicate controls to drop redundant rows, confirm grid + stats update.
- Download an error report and open it in Excel to verify the `Errors` tab references the same cells highlighted in the UI.

Future enhancements include whitespace trimming, reference-list validation, and collaborative editing.

