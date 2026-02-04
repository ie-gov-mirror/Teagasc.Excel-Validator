from __future__ import annotations

import math
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from threading import Lock
from typing import Any, Dict, Iterable, List, Optional, Tuple
import json
import os
import time
from uuid import uuid4

import pandas as pd
from openpyxl.styles import PatternFill

TYPE_PRIORITY = ["integer", "float", "boolean", "date", "string"]
ALLOWED_TYPES = set(TYPE_PRIORITY)
MAX_DUPLICATE_GROUPS_IN_PAYLOAD = 500
MAX_ROWS = int(os.getenv("MAX_ROWS", "50000"))
MAX_COLUMNS = int(os.getenv("MAX_COLUMNS", "200"))
SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", "3600"))
MAX_SESSIONS = int(os.getenv("MAX_SESSIONS", "100"))
SESSION_STORE_DIR = Path(os.getenv("SESSION_STORE_DIR", "data/sessions"))
SESSION_STORE_MODE = os.getenv("SESSION_STORE_MODE", "filesystem").lower()
FORMULA_PREFIXES = ("=", "+", "-", "@")


@dataclass
class SessionData:
    rows: List[Dict[str, Any]]
    columns: List[str]
    detected_types: Dict[str, str]
    column_info: List[Dict[str, Any]]
    errors: List[Dict[str, Any]] = field(default_factory=list)
    duplicate_groups: List[List[int]] = field(default_factory=list)
    original_filename: str = "uploaded.xlsx"
    overrides: Dict[str, str] = field(default_factory=dict)
    workbook_bytes: bytes = b""
    sheet_name: str = ""
    sheet_names: List[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    last_access: float = field(default_factory=time.time)


class SessionStore:
    def __init__(self) -> None:
        self._sessions: Dict[str, SessionData] = {}
        self._lock = Lock()
        self._store_dir = SESSION_STORE_DIR
        if SESSION_STORE_MODE == "filesystem":
            self._store_dir.mkdir(parents=True, exist_ok=True)

    def create_session(self, session: SessionData) -> str:
        session_id = str(uuid4())
        now = time.time()
        session.created_at = now
        session.last_access = now
        with self._lock:
            self._sessions[session_id] = session
            self._persist(session_id, session)
            self._cleanup_locked()
            return session_id

    def get(self, session_id: str) -> SessionData:
        with self._lock:
            session = self._sessions.get(session_id)
            if session and not self._is_expired(session):
                session.last_access = time.time()
                self._persist_meta(session_id, session)
                return session
            if session and self._is_expired(session):
                self._delete_locked(session_id)
            session = self._load(session_id)
            if not session:
                raise KeyError("Session not found")
            if self._is_expired(session):
                self._delete_locked(session_id)
                raise KeyError("Session not found")
            session.last_access = time.time()
            self._sessions[session_id] = session
            self._persist_meta(session_id, session)
            self._cleanup_locked()
            return session

    def update(self, session_id: str, session: SessionData) -> None:
        with self._lock:
            if session_id not in self._sessions and not self._meta_path(session_id).exists():
                raise KeyError("Session not found")
            session.last_access = time.time()
            self._sessions[session_id] = session
            self._persist(session_id, session)
            self._cleanup_locked()

    def _meta_path(self, session_id: str) -> Path:
        return self._store_dir / f"{session_id}.meta.json"

    def _session_path(self, session_id: str) -> Path:
        return self._store_dir / f"{session_id}.json"

    def _bytes_path(self, session_id: str) -> Path:
        return self._store_dir / f"{session_id}.bin"

    def _write_json_atomic(self, path: Path, payload: Dict[str, Any]) -> None:
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_text(json.dumps(payload), encoding="utf-8")
        temp_path.replace(path)

    def _write_bytes_atomic(self, path: Path, payload: bytes) -> None:
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_bytes(payload)
        temp_path.replace(path)

    def _serialize_session(self, session: SessionData) -> Dict[str, Any]:
        return {
            "rows": session.rows,
            "columns": session.columns,
            "detected_types": session.detected_types,
            "column_info": session.column_info,
            "errors": session.errors,
            "duplicate_groups": session.duplicate_groups,
            "original_filename": session.original_filename,
            "overrides": session.overrides,
            "sheet_name": session.sheet_name,
            "sheet_names": session.sheet_names,
            "created_at": session.created_at,
            "last_access": session.last_access,
        }

    def _deserialize_session(self, payload: Dict[str, Any], workbook_bytes: bytes) -> SessionData:
        return SessionData(
            rows=payload.get("rows", []),
            columns=payload.get("columns", []),
            detected_types=payload.get("detected_types", {}),
            column_info=payload.get("column_info", []),
            errors=payload.get("errors", []),
            duplicate_groups=payload.get("duplicate_groups", []),
            original_filename=payload.get("original_filename", "uploaded.xlsx"),
            overrides=payload.get("overrides", {}),
            workbook_bytes=workbook_bytes,
            sheet_name=payload.get("sheet_name", ""),
            sheet_names=payload.get("sheet_names", []),
            created_at=payload.get("created_at", time.time()),
            last_access=payload.get("last_access", time.time()),
        )

    def _persist_meta(self, session_id: str, session: SessionData) -> None:
        if SESSION_STORE_MODE != "filesystem":
            return
        meta = {
            "created_at": session.created_at,
            "last_access": session.last_access,
        }
        self._write_json_atomic(self._meta_path(session_id), meta)

    def _persist(self, session_id: str, session: SessionData) -> None:
        if SESSION_STORE_MODE != "filesystem":
            return
        payload = self._serialize_session(session)
        self._write_json_atomic(self._session_path(session_id), payload)
        self._write_bytes_atomic(self._bytes_path(session_id), session.workbook_bytes)
        self._persist_meta(session_id, session)

    def _load(self, session_id: str) -> Optional[SessionData]:
        if SESSION_STORE_MODE != "filesystem":
            return None
        session_path = self._session_path(session_id)
        bytes_path = self._bytes_path(session_id)
        if not session_path.exists() or not bytes_path.exists():
            return None
        payload = json.loads(session_path.read_text(encoding="utf-8"))
        workbook_bytes = bytes_path.read_bytes()
        return self._deserialize_session(payload, workbook_bytes)

    def _delete_locked(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        if SESSION_STORE_MODE != "filesystem":
            return
        for path in (self._session_path(session_id), self._bytes_path(session_id), self._meta_path(session_id)):
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                pass

    def _is_expired(self, session: SessionData) -> bool:
        if SESSION_TTL_SECONDS <= 0:
            return False
        return (time.time() - session.last_access) > SESSION_TTL_SECONDS

    def _cleanup_locked(self) -> None:
        expired = [session_id for session_id, session in self._sessions.items() if self._is_expired(session)]
        for session_id in expired:
            self._delete_locked(session_id)
        if SESSION_STORE_MODE != "filesystem":
            self._enforce_max_sessions()
            return
        self._cleanup_filesystem()
        self._enforce_max_sessions()

    def _cleanup_filesystem(self) -> None:
        if SESSION_TTL_SECONDS <= 0:
            return
        for meta_path in self._store_dir.glob("*.meta.json"):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                last_access = meta.get("last_access", 0)
                if (time.time() - last_access) > SESSION_TTL_SECONDS:
                    session_id = meta_path.stem.replace(".meta", "")
                    self._delete_locked(session_id)
            except (OSError, json.JSONDecodeError):
                continue

    def _enforce_max_sessions(self) -> None:
        if MAX_SESSIONS <= 0:
            return
        if SESSION_STORE_MODE != "filesystem":
            while len(self._sessions) > MAX_SESSIONS:
                oldest_id = min(self._sessions.items(), key=lambda item: item[1].last_access)[0]
                self._delete_locked(oldest_id)
            return
        meta_entries = []
        for meta_path in self._store_dir.glob("*.meta.json"):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                meta_entries.append((meta_path, meta.get("last_access", 0)))
            except (OSError, json.JSONDecodeError):
                continue
        if len(meta_entries) <= MAX_SESSIONS:
            return
        meta_entries.sort(key=lambda entry: entry[1])
        excess = len(meta_entries) - MAX_SESSIONS
        for meta_path, _ in meta_entries[:excess]:
            session_id = meta_path.stem.replace(".meta", "")
            self._delete_locked(session_id)


session_store = SessionStore()


def process_uploaded_file(file_bytes: bytes, filename: str) -> Tuple[SessionData, Dict[str, Any]]:
    excel_file = pd.ExcelFile(BytesIO(file_bytes))
    sheet_names = excel_file.sheet_names or ["Sheet1"]
    sheet_name = sheet_names[0]
    (
        rows,
        columns,
        detected_types,
        column_info,
        errors,
        duplicate_groups,
    ) = parse_sheet(file_bytes, sheet_name)
    session = SessionData(
        rows=rows,
        columns=columns,
        detected_types=detected_types,
        column_info=column_info,
        errors=errors,
        duplicate_groups=duplicate_groups,
        original_filename=filename or "uploaded.xlsx",
        workbook_bytes=file_bytes,
        sheet_name=sheet_name,
        sheet_names=sheet_names,
    )
    payload = build_frontend_payload(
        column_info,
        rows,
        errors,
        duplicate_groups,
        sheet_name,
        sheet_names,
    )
    return session, payload


def parse_sheet(
    file_bytes: bytes,
    sheet_name: Optional[str],
) -> Tuple[
    List[Dict[str, Any]],
    List[str],
    Dict[str, str],
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    List[List[int]],
]:
    rows, columns = read_excel_into_rows(file_bytes, sheet_name=sheet_name)
    detected_types = detect_types(rows, columns)
    column_info = [
        {
            "name": column,
            "detectedType": detected_types[column],
            "overrideType": None,
            "nullable": True,
        }
        for column in columns
    ]
    column_specs = [
        {"name": column["name"], "expectedType": column["detectedType"], "nullable": column.get("nullable", True)}
        for column in column_info
    ]
    errors, duplicate_groups = validate_rows(rows, column_specs)
    return rows, columns, detected_types, column_info, errors, duplicate_groups


def revalidate(
    session: SessionData,
    rows: List[Dict[str, Any]],
    overrides: Dict[str, str],
    column_info_payload: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    if column_info_payload:
        session.column_info = [
            {
                "name": column["name"],
                "detectedType": column.get("detectedType") or session.detected_types.get(column["name"], "string"),
                "overrideType": column.get("overrideType"),
                "nullable": column.get("nullable", True),
            }
            for column in column_info_payload
        ]
        session.columns = [column["name"] for column in session.column_info]
    coerced_overrides = {
        column: _normalize_type(value) for column, value in overrides.items() if column in session.columns
    }
    column_specs: List[Dict[str, Any]] = []
    for column in session.column_info:
        column_name = column["name"]
        override_type = coerced_overrides.get(column_name) or column.get("overrideType")
        if override_type:
            column["overrideType"] = override_type
        detected_type = column.get("detectedType") or session.detected_types.get(column_name, "string")
        expected_type = override_type or detected_type or "string"
        column_specs.append(
            {
                "name": column_name,
                "expectedType": expected_type,
                "nullable": column.get("nullable", True),
            }
        )
    errors, duplicate_groups = validate_rows(rows, column_specs)
    session.rows = rows
    session.overrides = coerced_overrides
    session.errors = errors
    session.duplicate_groups = duplicate_groups
    session.detected_types = {spec["name"]: spec["expectedType"] for spec in column_specs}
    payload = build_frontend_payload(
        session.column_info,
        rows,
        errors,
        duplicate_groups,
        session.sheet_name,
        session.sheet_names,
    )
    return payload


def remove_rows(session: SessionData, row_ids: Iterable[int]) -> List[Dict[str, Any]]:
    removal_set = set(row_ids)
    filtered_rows = [row for row in session.rows if row["rowId"] not in removal_set]
    # Reassign rowId to keep ordering predictable
    for idx, row in enumerate(filtered_rows):
        row["rowId"] = idx
    session.rows = filtered_rows
    return filtered_rows


def apply_row_deltas(rows: List[Dict[str, Any]], delta_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not delta_rows:
        return rows
    index_map = {row["rowId"]: idx for idx, row in enumerate(rows)}
    updated = list(rows)
    for delta in delta_rows:
        row_id = delta.get("rowId")
        if row_id is None:
            continue
        index = index_map.get(row_id)
        if index is None:
            continue
        updated[index] = {
            "rowId": row_id,
            "values": delta.get("values", {}),
        }
    return updated


def generate_error_report(session: SessionData) -> bytes:
    return generate_error_report_from_rows(session.rows, session.errors)


def generate_error_report_from_rows(
    rows: List[Dict[str, Any]],
    errors: List[Dict[str, Any]],
) -> bytes:
    df = pd.DataFrame([row["values"] for row in rows])
    df = _sanitize_dataframe(df)
    error_map = {(error["rowId"], error["column"]): error for error in errors}
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Data")
        workbook = writer.book
        worksheet = writer.sheets["Data"]
        red_fill = PatternFill(start_color="FFFFC7CE", end_color="FFFFC7CE", fill_type="solid")
        for (row_id, column), error in error_map.items():
            if column not in df.columns:
                continue
            col_idx = df.columns.get_loc(column) + 1
            cell = worksheet.cell(row=row_id + 2, column=col_idx)
            cell.fill = red_fill
        summary = pd.DataFrame(
            [
                {
                    "Row": error["rowId"] + 2,
                    "Column": error["column"],
                    "Expected Type": error["expectedType"],
                    "Value": _escape_excel_formula(error["actualValue"]),
                    "Message": error["message"],
                }
                for error in errors
            ]
        )
        if not summary.empty:
            summary = _sanitize_dataframe(summary)
            summary.to_excel(writer, index=False, sheet_name="Errors")
    buffer.seek(0)
    return buffer.getvalue()


def export_rows_to_excel(rows: List[Dict[str, Any]], columns: List[Dict[str, Any]]) -> bytes:
    ordered_columns = [column["name"] for column in columns] if columns else []
    data = []
    for row in rows:
        record = row["values"] if "values" in row else row
        if ordered_columns:
            record = {column: record.get(column) for column in ordered_columns}
        data.append(record)
    df = pd.DataFrame(data)
    if ordered_columns:
        missing = [column for column in ordered_columns if column not in df.columns]
        for column in missing:
            df[column] = None
        df = df[ordered_columns]
    df = _sanitize_dataframe(df)
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Edited Data")
    buffer.seek(0)
    return buffer.getvalue()


def read_excel_into_rows(
    file_bytes: bytes,
    sheet_name: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    try:
        df = pd.read_excel(BytesIO(file_bytes), sheet_name=sheet_name, nrows=MAX_ROWS + 1)
    except ValueError as exc:
        raise ValueError("Unable to read the uploaded Excel file.") from exc
    if len(df) > MAX_ROWS:
        raise ValueError(f"Workbook exceeds the maximum row limit of {MAX_ROWS}.")
    original_columns = list(df.columns)
    columns = _dedupe_columns(original_columns)
    if len(columns) > MAX_COLUMNS:
        raise ValueError(f"Workbook exceeds the maximum column limit of {MAX_COLUMNS}.")
    na_mask = df.isna()
    rows: List[Dict[str, Any]] = []
    for idx in range(len(df)):
        row_series = df.iloc[idx]
        mask_series = na_mask.iloc[idx]
        normalized: Dict[str, Any] = {}
        for col_name, original in zip(columns, original_columns):
            if bool(mask_series[original]):
                normalized[col_name] = None
            else:
                normalized[col_name] = _normalize_cell_value(row_series[original])
        rows.append({"rowId": idx, "values": normalized})
    return rows, columns


def detect_types(rows: List[Dict[str, Any]], columns: List[str]) -> Dict[str, str]:
    detected: Dict[str, str] = {}
    for column in columns:
        values = [row["values"].get(column) for row in rows]
        detected[column] = detect_column_type(values)
    return detected


def detect_column_type(values: Iterable[Any]) -> str:
    scores = {type_name: 0 for type_name in TYPE_PRIORITY}
    for value in values:
        if _is_null(value):
            continue
        if _looks_like_int(value):
            scores["integer"] += 1
            continue
        if _looks_like_float(value):
            scores["float"] += 1
            continue
        if _looks_like_bool(value):
            scores["boolean"] += 1
            continue
        if _looks_like_date(value):
            scores["date"] += 1
            continue
        scores["string"] += 1
    best_type = max(TYPE_PRIORITY, key=lambda type_name: (scores[type_name], -TYPE_PRIORITY.index(type_name)))
    if scores[best_type] == 0:
        return "string"
    return best_type


def validate_rows(
    rows: List[Dict[str, Any]],
    column_specs: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[List[int]]]:
    errors: List[Dict[str, Any]] = []
    for row in rows:
        for spec in column_specs:
            column = spec["name"]
            expected_type = spec["expectedType"]
            nullable = spec.get("nullable", True)
            value = row["values"].get(column)
            if not _is_valid(value, expected_type, nullable):
                message = "Value required" if _is_null(value) and not nullable else f"Expected {expected_type}, received '{value}'"
                errors.append(
                    {
                        "rowId": row["rowId"],
                        "column": column,
                        "expectedType": expected_type,
                        "actualValue": value,
                        "message": message,
                    }
                )
    duplicate_groups = identify_duplicates(rows, [spec["name"] for spec in column_specs])
    return errors, duplicate_groups


def identify_duplicates(rows: List[Dict[str, Any]], columns: List[str]) -> List[List[int]]:
    seen: Dict[Tuple[Any, ...], List[int]] = {}
    for row in rows:
        key = tuple(_coerce_duplicate_value(row["values"].get(column)) for column in columns)
        seen.setdefault(key, []).append(row["rowId"])
    return [group for group in seen.values() if len(group) > 1]


def build_frontend_payload(
    columns: List[Dict[str, Any]],
    rows: List[Dict[str, Any]],
    errors: List[Dict[str, Any]],
    duplicate_groups: List[List[int]],
    sheet_name: str,
    sheet_names: List[str],
) -> Dict[str, Any]:
    duplicate_count = len(duplicate_groups)
    include_groups = duplicate_count <= MAX_DUPLICATE_GROUPS_IN_PAYLOAD
    return {
        "columns": columns,
        "rows": rows,
        "errors": errors,
        "duplicateGroups": duplicate_groups if include_groups else [],
        "duplicateGroupCount": duplicate_count,
        "duplicateGroupsDeferred": not include_groups,
        "sheetName": sheet_name,
        "sheetNames": sheet_names,
    }


def _dedupe_columns(columns: Iterable[Any]) -> List[str]:
    seen: Dict[str, int] = {}
    unique: List[str] = []
    for index, column in enumerate(columns, start=1):
        base = "" if column is None else str(column)
        if not base.strip():
            base = f"Column {index}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        if count == 1:
            unique.append(base)
        else:
            unique.append(f"{base} ({count})")
    return unique


def _normalize_cell_value(value: Any) -> Any:
    if hasattr(value, "item"):
        try:
            value = value.item()
        except Exception:
            pass
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def _escape_excel_formula(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    stripped = value.lstrip()
    if stripped and stripped[0] in FORMULA_PREFIXES:
        return f"'{value}"
    return value


def _sanitize_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    sanitized = df.copy()
    for column in sanitized.columns:
        if sanitized[column].dtype == object:
            sanitized[column] = sanitized[column].map(_escape_excel_formula)
    return sanitized


def _is_null(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, float):
        return math.isnan(value)
    return False


def _looks_like_int(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return value.is_integer()
    if isinstance(value, str):
        value = value.strip()
        if value.startswith("-"):
            return value[1:].isdigit()
        return value.isdigit()
    return False


def _looks_like_float(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, str):
        try:
            float(value)
            return True
        except ValueError:
            return False
    return False


def _looks_like_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return True
    if isinstance(value, str):
        return value.strip().lower() in {"true", "false", "yes", "no", "0", "1"}
    if isinstance(value, (int, float)):
        return value in {0, 1}
    return False


def _looks_like_date(value: Any) -> bool:
    if isinstance(value, pd.Timestamp):
        return True
    if isinstance(value, str):
        if not value.strip():
            return False
        parsed = pd.to_datetime(value, errors="coerce")
        return parsed is not pd.NaT and not pd.isna(parsed)
    return False


def _is_valid(value: Any, expected_type: str, nullable: bool = True) -> bool:
    if expected_type not in ALLOWED_TYPES:
        expected_type = "string"
    if _is_null(value):
        return nullable
    if expected_type == "string":
        return True
    if expected_type == "integer":
        return _looks_like_int(value)
    if expected_type == "float":
        return _looks_like_float(value)
    if expected_type == "boolean":
        return _looks_like_bool(value)
    if expected_type == "date":
        return _looks_like_date(value)
    return True


def _coerce_duplicate_value(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().lower()
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def _normalize_type(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    normalized = value.lower()
    return normalized if normalized in ALLOWED_TYPES else None

