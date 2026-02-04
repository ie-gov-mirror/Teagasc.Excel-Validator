import logging
import os
import time
from typing import Any, Callable, Dict

from fastapi import FastAPI, File, HTTPException, UploadFile, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import ORJSONResponse, StreamingResponse

from .schemas import (
    DuplicateRemovalRequest,
    ExportRequest,
    ReportRequest,
    SheetRequest,
    UploadResponse,
    ValidateRequest,
    ValidateResponse,
)
from .services.excel_service import (
    apply_row_deltas,
    build_frontend_payload,
    generate_error_report,
    generate_error_report_from_rows,
    export_rows_to_excel,
    parse_sheet,
    process_uploaded_file,
    remove_rows,
    revalidate,
    session_store,
)

logger = logging.getLogger("excel_checker")
if not logger.handlers:
    logging.basicConfig(level=logging.INFO)


def log_timing(label: str, started_at: float, extra: Dict[str, Any] | None = None) -> None:
    duration = (time.perf_counter() - started_at) * 1000
    payload = {"duration_ms": round(duration, 2)}
    if extra:
        payload.update(extra)
    logger.info("%s %s", label, payload)


app = FastAPI(title="Excel Checker API", version="0.1.0", default_response_class=ORJSONResponse)

raw_origins = os.getenv("CORS_ALLOW_ORIGINS", "").strip()
if raw_origins:
    allowed_origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
else:
    allowed_origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
allow_credentials = os.getenv("CORS_ALLOW_CREDENTIALS", "false").lower() in {"1", "true", "yes"}
if allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )
app.add_middleware(GZipMiddleware, minimum_size=1024)

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
UPLOAD_CHUNK_BYTES = int(os.getenv("UPLOAD_CHUNK_BYTES", str(1024 * 1024)))


async def read_upload_bytes(upload_file: UploadFile, max_bytes: int) -> bytes:
    total = 0
    chunks = []
    while True:
        chunk = await upload_file.read(UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail="Uploaded file is too large.")
        chunks.append(chunk)
    return b"".join(chunks)


@app.post("/api/upload", response_model=UploadResponse)
async def upload_excel(file: UploadFile = File(...)) -> Any:
    started_at = time.perf_counter()
    file_bytes = await read_upload_bytes(file, MAX_UPLOAD_BYTES)
    try:
        session, payload = process_uploaded_file(file_bytes, file.filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session_id = session_store.create_session(session)
    payload["sessionId"] = session_id
    log_timing(
        "upload",
        started_at,
        {
            "rows": len(payload.get("rows", [])),
            "columns": len(payload.get("columns", [])),
            "sheet": payload.get("sheetName", ""),
        },
    )
    return payload


@app.post("/api/validate", response_model=ValidateResponse)
async def validate_excel(payload: ValidateRequest) -> Any:
    started_at = time.perf_counter()
    try:
        session = session_store.get(payload.sessionId)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    rows = [row.dict() for row in payload.rows]
    delta_rows = [row.dict() for row in payload.rowsDelta]
    columns_payload = [column.dict() for column in payload.columns]
    if rows:
        session.rows = rows
    if delta_rows:
        rows = apply_row_deltas(session.rows, delta_rows)
        session.rows = rows
    if not rows:
        rows = session.rows
    result = revalidate(session, rows, payload.columnTypes, columns_payload)
    session_store.update(payload.sessionId, session)
    result["sessionId"] = payload.sessionId
    log_timing(
        "validate",
        started_at,
        {
            "rows": len(rows),
            "columns": len(columns_payload),
            "overrides": len(payload.columnTypes or {}),
        },
    )
    return result


@app.post("/api/duplicates/remove", response_model=ValidateResponse)
async def remove_duplicates(request: DuplicateRemovalRequest) -> Any:
    started_at = time.perf_counter()
    try:
        session = session_store.get(request.sessionId)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    updated_rows = remove_rows(session, request.rowIds)
    result = revalidate(session, updated_rows, session.overrides)
    session_store.update(request.sessionId, session)
    result["sessionId"] = request.sessionId
    log_timing(
        "remove_duplicates",
        started_at,
        {"removed": len(request.rowIds), "rows": len(updated_rows)},
    )
    return result


@app.get("/api/report/{session_id}")
async def download_report(session_id: str) -> StreamingResponse:
    started_at = time.perf_counter()
    session = None
    try:
        try:
            session = session_store.get(session_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Session not found") from exc
        report_bytes = generate_error_report(session)
        filename = session.original_filename.rsplit(".", 1)[0] + "_report.xlsx"
        return StreamingResponse(
            iter([report_bytes]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    finally:
        log_timing(
            "report:session",
            started_at,
            {"rows": len(session.rows) if session else 0},
        )


@app.post("/api/export")
async def export_sheet(request: ExportRequest) -> StreamingResponse:
    started_at = time.perf_counter()
    try:
        if not request.rows:
            raise HTTPException(status_code=400, detail="No data provided for export.")
        export_bytes = export_rows_to_excel(
            [row.dict() for row in request.rows],
            [column.dict() for column in request.columns],
        )
        filename = (request.sessionId or "edited").split(".")[0] + "_edited.xlsx"
        return StreamingResponse(
            iter([export_bytes]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    finally:
        log_timing(
            "export_sheet",
            started_at,
            {"rows": len(request.rows), "columns": len(request.columns)},
        )


@app.post("/api/report")
async def download_report_from_payload(request: ReportRequest) -> StreamingResponse:
    started_at = time.perf_counter()
    try:
        if not request.rows or not request.errors:
            raise HTTPException(status_code=400, detail="Rows and errors are required.")
        report_bytes = generate_error_report_from_rows(
            [row.dict() for row in request.rows],
            [error.dict() for error in request.errors],
        )
        filename = "validation_report.xlsx"
        return StreamingResponse(
            iter([report_bytes]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    finally:
        log_timing(
            "report:payload",
            started_at,
            {"rows": len(request.rows), "errors": len(request.errors)},
        )


@app.post("/api/sheet", response_model=UploadResponse)
async def switch_sheet(request: SheetRequest) -> Any:
    started_at = time.perf_counter()
    try:
        session = session_store.get(request.sessionId)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    if request.sheetName not in session.sheet_names:
        raise HTTPException(status_code=400, detail="Sheet not found in workbook.")
    try:
        (
            rows,
            columns,
            detected_types,
            column_info,
            errors,
            duplicate_groups,
        ) = parse_sheet(session.workbook_bytes, request.sheetName)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.rows = rows
    session.columns = columns
    session.detected_types = detected_types
    session.column_info = column_info
    session.errors = errors
    session.duplicate_groups = duplicate_groups
    session.sheet_name = request.sheetName
    session.overrides = {}
    session_store.update(request.sessionId, session)
    payload = build_frontend_payload(
        column_info,
        rows,
        errors,
        duplicate_groups,
        request.sheetName,
        session.sheet_names,
    )
    payload["sessionId"] = request.sessionId
    log_timing(
        "switch_sheet",
        started_at,
        {"sheet": request.sheetName, "rows": len(rows), "columns": len(columns)},
    )
    return payload

