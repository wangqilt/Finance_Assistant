from __future__ import annotations

import os
import re
import shutil
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Literal
from zipfile import BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils import column_index_from_string
from openpyxl.utils.exceptions import IllegalCharacterError, InvalidFileException
from openpyxl.worksheet.worksheet import Worksheet

from backend.invoice.schema import InvoiceRecord


_LEDGER_LOCK = threading.RLock()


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


def _load_workbook(path: Path) -> Workbook:
    try:
        # Windows 上读句柄也会阻止其它线程替换文件。写入流程已持有同一把锁。
        with _LEDGER_LOCK:
            return load_workbook(path, data_only=False)
    except (OSError, BadZipFile, InvalidFileException, ValueError, KeyError) as exc:
        raise LedgerError(f"无法读取台账 {path.name}：{exc}") from exc


def audit_workbook(path: Path) -> LedgerAudit:
    path = Path(path)
    return _audit(_load_workbook(path), path)


def _audit(wb: Workbook, path: Path) -> LedgerAudit:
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
                if cell.data_type == "f":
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
        if text in header_index and text in mapping.values():
            raise LedgerError(f"表头 '{text}' 重复，请改用列字母指定")
        if text:
            header_index[text] = index

    columns: dict[str, int] = {}
    for field_name, target in mapping.items():
        target_text = str(target).strip()
        if target_text in header_index:
            index = header_index[target_text]
        elif re.fullmatch(r"[A-Za-z]{1,3}", target_text):
            index = column_index_from_string(target_text.upper()) - 1
            if index >= 16384:
                raise LedgerError(f"列 '{target_text}' 超出 Excel 范围")
        else:
            raise LedgerError(f"列 '{target_text}' 不存在")
        if index in columns.values():
            raise LedgerError(f"多个字段映射到同一列：{target_text}")
        columns[field_name] = index
    return columns


def _table(wb: Workbook, sheet_name: str, header_row: int) -> tuple[Worksheet, list[str]]:
    try:
        ws = wb[sheet_name] if sheet_name else wb.worksheets[0]
    except (KeyError, IndexError) as exc:
        raise LedgerError(f"工作表不存在: {sheet_name}") from exc
    if not isinstance(ws, Worksheet) or not 1 <= header_row <= ws.max_row:
        raise LedgerError(f"台账表头行不存在：第 {header_row} 行")
    headers = [_cell_text(cell.value) for cell in ws[header_row]]
    if not any(headers):
        raise LedgerError(f"台账表头为空：第 {header_row} 行")
    return ws, headers


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _summary(headers: list[str], values: tuple[Any, ...]) -> dict[str, Any]:
    return {
        header or str(i): value.isoformat() if isinstance(value, (date, time)) else
        str(value) if isinstance(value, timedelta) else value
        for i, (header, value) in enumerate(zip(headers, values))
    }


def recent_rows(path: Path, sheet_name: str, header_row: int, limit: int) -> list[dict[str, Any]]:
    ws, headers = _table(_load_workbook(path), sheet_name, header_row)
    rows = ws.iter_rows(min_row=header_row + 1, values_only=True)
    recent = deque((row for row in rows if any(v is not None for v in row)), maxlen=limit)
    return [_summary(headers, values) for values in recent]


def _find_existing_with_row(
    ws: Worksheet,
    headers: list[str],
    columns: dict[str, int],
    invoice_code: str | None,
    invoice_number: str | None,
    header_row: int,
) -> tuple[int, dict[str, Any]] | None:
    target_number = _cell_text(invoice_number)
    if not target_number:
        return None
    target_code = _cell_text(invoice_code)

    if "invoice_number" not in columns:
        raise LedgerError("列映射缺少 invoice_number")
    num_col = columns["invoice_number"]
    code_col = columns.get("invoice_code")

    rows = ws.iter_rows(min_row=header_row + 1, values_only=True)
    for row_number, values in enumerate(rows, start=header_row + 1):
        if num_col >= len(values):
            continue
        if _cell_text(values[num_col]) != target_number:
            continue
        if code_col is not None:
            code_value = values[code_col] if code_col < len(values) else None
            if _cell_text(code_value) != target_code:
                continue
        return row_number, _summary(headers, values)
    return None


def find_existing(
    path: Path,
    mapping: dict[str, str],
    invoice_code: str | None,
    invoice_number: str | None,
    sheet_name: str = "",
    header_row: int = 1,
) -> dict[str, Any] | None:
    if not _cell_text(invoice_number):
        return None
    ws, headers = _table(_load_workbook(Path(path)), sheet_name, header_row)
    found = _find_existing_with_row(
        ws, headers, resolve_columns(headers, mapping), invoice_code, invoice_number, header_row
    )
    return found[1] if found is not None else None


def _save_with_backup(wb: Workbook, path: Path, backup_dir: Path) -> None:
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    with NamedTemporaryFile(dir=backup_dir, prefix=f"{path.stem}-{stamp}-", suffix=path.suffix,
                            delete=False) as backup:
        backup_path = Path(backup.name)
    try:
        shutil.copy2(path, backup_path)
    except OSError:
        backup_path.unlink(missing_ok=True)
        raise

    # 同目录写完再替换，保存中断或 Excel 正占用时不截断原文件。
    with NamedTemporaryFile(dir=path.parent, prefix=f".{path.stem}-", suffix=path.suffix,
                            delete=False) as temp:
        staged = Path(temp.name)
    try:
        wb.save(staged)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _append_record_locked(
    path: Path,
    mapping: dict[str, str],
    record: InvoiceRecord,
    backup_dir: Path,
    sheet_name: str = "",
    header_row: int = 1,
) -> AppendResult:
    path = Path(path)
    invoice_number = _cell_text(record.invoice_number)
    if not invoice_number:
        raise LedgerError("缺少发票号码，拒绝写入")

    wb = _load_workbook(path)
    audit = _audit(wb, path)
    if audit.blocked_reasons:
        raise LedgerError("；".join(audit.blocked_reasons))

    ws, headers = _table(wb, sheet_name, header_row)
    columns = resolve_columns(headers, mapping)
    existing = _find_existing_with_row(ws, headers, columns, record.invoice_code, invoice_number, header_row)
    if existing is not None:
        row_number, summary = existing
        hint = "" if "invoice_code" in columns else "（未映射发票代码，仅按号码查重，请人工核对）"
        return AppendResult(
            status="duplicate",
            row=row_number,
            message=f"已存在{hint}：第 {row_number} 行 {summary}",
        )

    new_row = ws.max_row + 1
    try:
        for field_name, index in columns.items():
            value = getattr(record, field_name)
            if value is None:
                continue
            cell = ws.cell(row=new_row, column=index + 1)
            cell.value = float(value) if isinstance(value, Decimal) else value
            if isinstance(value, str):
                cell.data_type = "s"
        _save_with_backup(wb, path, Path(backup_dir))
    except (OSError, ValueError, IllegalCharacterError) as exc:
        raise LedgerError(f"台账写入失败，请检查文件是否被占用或字段格式是否正确：{exc}") from exc
    return AppendResult(status="written", row=new_row, message=f"已写入第 {new_row} 行")


def append_record(
    path: Path,
    mapping: dict[str, str],
    record: InvoiceRecord,
    backup_dir: Path,
    sheet_name: str = "",
    header_row: int = 1,
) -> AppendResult:
    with _LEDGER_LOCK:
        return _append_record_locked(path, mapping, record, backup_dir, sheet_name, header_row)
