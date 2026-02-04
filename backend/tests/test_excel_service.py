from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from app.services.excel_service import (  # noqa: E402
    detect_column_type,
    identify_duplicates,
    validate_rows,
    _dedupe_columns,
    _escape_excel_formula,
)


def test_detect_column_type_prefers_integer_when_majority_numeric():
    values = [1, "2", "03", None, ""]
    assert detect_column_type(values) == "integer"


def test_validate_rows_marks_invalid_cells():
    rows = [{"rowId": 0, "values": {"Age": "abc", "Name": "Sam"}}]
    column_specs = [
        {"name": "Age", "expectedType": "integer", "nullable": True},
        {"name": "Name", "expectedType": "string", "nullable": True},
    ]
    errors, duplicate_groups = validate_rows(rows, column_specs)
    assert len(errors) == 1
    assert errors[0]["column"] == "Age"
    assert duplicate_groups == []


def test_identify_duplicates_groups_matching_rows():
    rows = [
        {"rowId": 0, "values": {"A": 1, "B": "x"}},
        {"rowId": 1, "values": {"A": 1, "B": "x"}},
        {"rowId": 2, "values": {"A": 2, "B": "y"}},
    ]
    groups = identify_duplicates(rows, ["A", "B"])
    assert groups == [[0, 1]]


def test_validate_rows_respects_nullable():
    rows = [{"rowId": 0, "values": {"Age": None, "Name": ""}}]
    column_specs = [
        {"name": "Age", "expectedType": "integer", "nullable": False},
        {"name": "Name", "expectedType": "string", "nullable": False},
    ]
    errors, _ = validate_rows(rows, column_specs)
    assert len(errors) == 2
    assert {error["column"] for error in errors} == {"Age", "Name"}


def test_escape_excel_formula_prefix():
    assert _escape_excel_formula("=SUM(A1:A2)").startswith("'")
    assert _escape_excel_formula("+1").startswith("'")
    assert _escape_excel_formula("safe") == "safe"


def test_dedupe_columns_handles_duplicates_and_blanks():
    columns = ["Name", "Name", "", None, "Age"]
    deduped = _dedupe_columns(columns)
    assert deduped[0] == "Name"
    assert deduped[1].startswith("Name (")
    assert deduped[2].startswith("Column ")
    assert deduped[3].startswith("Column ")
    assert "Age" in deduped

