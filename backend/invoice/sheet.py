from __future__ import annotations

import re
import shutil
import threading
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

from backend.invoice.schema import InvoiceRecord


_LEDGER_LOCK = threading.Lock()


class LedgerError(Exception):
    """台账读写错误：映射、审计、查重或写入失败。"""


@dataclass
class LedgerAudit:
    blocked_reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    has_merged_cells: bool = False
    has_formulas: bool = False
    has_charts: bool = False
    has_images: bool = False
    has_pivot: bool = False
    has_macros: bool = False
    has_external_links: bool = False
    has_data_validation: bool = False
    has_conditional_formatting: bool = False


@dataclass
class AppendResult:
    status: Literal["written", "duplicate"]
    row: int | None
    message: str


def _load_workbook(path: Path):
    path = Path(path)
    return load_workbook(path, keep_vba=path.suffix.lower() == ".xlsm", data_only=False)


def audit_workbook(path: Path) -> LedgerAudit:
    path = Path(path)
    wb = _load_workbook(path)
    audit = LedgerAudit()
    audit.has_macros = path.suffix.lower() == ".xlsm"

    merged_notes: list[str] = []
    formula_notes: list[str] = []
    for ws in wb.worksheets:
        for merged_range in ws.merged_cells.ranges:
            if len(merged_notes) < 5:
                merged_notes.append(f"{ws.title}!{merged_range}")
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    audit.has_formulas = True
                    if len(formula_notes) < 5:
                        formula_notes.append(f"{ws.title}!{cell.coordinate}")
        if getattr(ws, "_charts", None):
            audit.has_charts = True
        if getattr(ws, "_images", None):
            audit.has_images = True
        pivots = getattr(ws, "_pivots", None)
        if pivots:
            audit.has_pivot = True
        dvs = getattr(ws, "data_validations", None)
        if dvs is not None and getattr(dvs, "dataValidation", None):
            audit.has_data_validation = True
        try:
            if list(ws.conditional_formatting):
                audit.has_conditional_formatting = True
        except TypeError:
            pass

    if merged_notes:
        audit.has_merged_cells = True
        audit.warnings.extend(f"合并单元格: {note}" for note in merged_notes)
    if formula_notes:
        audit.warnings.extend(f"公式单元格: {note}" for note in formula_notes)
    if getattr(wb, "_pivots", None):
        audit.has_pivot = True
    if getattr(wb, "_external_links", None):
        audit.has_external_links = True

    blocked_parts: list[str] = []
    if audit.has_macros:
        blocked_parts.append("宏（.xlsm）")
    if audit.has_charts:
        blocked_parts.append("图表")
    if audit.has_pivot:
        blocked_parts.append("透视表")
    if audit.has_images:
        blocked_parts.append("图片")
    if blocked_parts:
        audit.blocked_reasons.append(
            "台账包含" + "、".join(blocked_parts) + "，openpyxl 写入会丢失内容；请另存为纯数据副本后再写入"
        )
    return audit


def load_mapping(path: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.split("#", 1)[0].strip().strip("\"'")
        if key not in InvoiceRecord.model_fields:
            raise LedgerError(f"column_mapping 含未知字段: {key}")
        if key and value:
            mapping[key] = value
    return mapping


def resolve_columns(headers: list[str], mapping: dict[str, str]) -> dict[str, int]:
    header_index: dict[str, int] = {}
    for index, header in enumerate(headers):
        if header is None:
            continue
        text = str(header).strip()
        if text and text not in header_index:
            header_index[text] = index

    columns: dict[str, int] = {}
    for field_name, target in mapping.items():
        target_text = str(target).strip()
        if target_text in header_index:
            columns[field_name] = header_index[target_text]
            continue
        if re.fullmatch(r"[A-Za-z]{1,3}", target_text):
            columns[field_name] = column_index_from_string(target_text.upper()) - 1
            continue
        raise LedgerError(f"列 '{target_text}' 不存在")
    return columns


def _headers_of(ws) -> list[Any]:
    first_row = next(ws.iter_rows(min_row=1, max_row=1), None)
    if first_row is None:
        return []
    return [cell.value for cell in first_row]


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _find_existing_with_row(
    path: Path,
    mapping: dict[str, str],
    invoice_code: str | None,
    invoice_number: str | None,
    sheet_name: str = "",
) -> tuple[int, dict[str, Any]] | None:
    target_number = _cell_text(invoice_number)
    if not target_number:
        return None
    target_code = _cell_text(invoice_code)

    wb = _load_workbook(path)
    try:
        ws = wb[sheet_name] if sheet_name else wb.active
    except KeyError as exc:
        raise LedgerError(f"工作表不存在: {sheet_name}") from exc

    headers = _headers_of(ws)
    columns = resolve_columns(headers, mapping)
    if "invoice_number" not in columns:
        raise LedgerError("列映射缺少 invoice_number")
    num_col = columns["invoice_number"]
    code_col = columns.get("invoice_code")

    for row_cells in ws.iter_rows(min_row=2):
        values = [cell.value for cell in row_cells]
        if num_col >= len(values):
            continue
        if _cell_text(values[num_col]) != target_number:
            continue
        code_value = values[code_col] if code_col is not None and code_col < len(values) else None
        if _cell_text(code_value) != target_code:
            continue
        summary = {
            (str(headers[i]).strip() if headers[i] is not None else str(i)): values[i]
            for i in range(min(len(headers), len(values)))
        }
        return row_cells[0].row, summary
    return None


def find_existing(
    path: Path,
    mapping: dict[str, str],
    invoice_code: str | None,
    invoice_number: str | None,
    sheet_name: str = "",
) -> dict[str, Any] | None:
    found = _find_existing_with_row(path, mapping, invoice_code, invoice_number, sheet_name)
    return found[1] if found is not None else None


def _append_record_locked(
    path: Path,
    mapping: dict[str, str],
    record: InvoiceRecord,
    backup_dir: Path,
    sheet_name: str = "",
) -> AppendResult:
    path = Path(path)
    invoice_number = _cell_text(record.invoice_number)
    if not invoice_number:
        raise LedgerError("缺少发票号码，拒绝写入")

    audit = audit_workbook(path)
    if audit.blocked_reasons:
        raise LedgerError("；".join(audit.blocked_reasons))

    existing = _find_existing_with_row(
        path, mapping, record.invoice_code, record.invoice_number, sheet_name
    )
    if existing is not None:
        row_number, summary = existing
        return AppendResult(
            status="duplicate",
            row=row_number,
            message=f"已存在：第 {row_number} 行 {summary}",
        )

    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = backup_dir / f"{path.stem}-{stamp}{path.suffix}"
    shutil.copy2(path, backup_path)

    wb = _load_workbook(path)
    try:
        ws = wb[sheet_name] if sheet_name else wb.active
    except KeyError as exc:
        raise LedgerError(f"工作表不存在: {sheet_name}") from exc

    headers = _headers_of(ws)
    columns = resolve_columns(headers, mapping)
    row_values: list[Any] = [None] * len(headers)
    for field_name, index in columns.items():
        value = getattr(record, field_name, None)
        if value is None:
            continue
        if isinstance(value, Decimal):
            value = float(value)
        if index >= len(row_values):
            row_values.extend([None] * (index + 1 - len(row_values)))
        row_values[index] = value

    ws.append(row_values)
    new_row = ws.max_row
    wb.save(path)
    return AppendResult(status="written", row=new_row, message=f"已写入第 {new_row} 行")


def append_record(
    path: Path,
    mapping: dict[str, str],
    record: InvoiceRecord,
    backup_dir: Path,
    sheet_name: str = "",
) -> AppendResult:
    with _LEDGER_LOCK:
        return _append_record_locked(path, mapping, record, backup_dir, sheet_name)
