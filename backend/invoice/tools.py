from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from pydantic import BaseModel

from backend.agent.session import SessionStore
from backend.agent.tools import ToolRegistry
from backend.config import Settings
from backend.invoice.extract import extract_invoice
from backend.invoice.ocr import OcrEngine
from backend.invoice.schema import InvoiceRecord
from backend.invoice.sheet import (
    LedgerError,
    append_record,
    find_existing,
    load_mapping,
)


@dataclass
class ToolContext:
    settings: Settings
    provider: Any
    ocr: OcrEngine
    sessions: SessionStore


class ParseInvoiceArgs(BaseModel):
    image_id: str


class FindInvoiceArgs(BaseModel):
    invoice_code: str | None = None
    invoice_number: str


class ListArgs(BaseModel):
    limit: int = 5


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False)


def _sheet_path(settings: Settings) -> Path:
    path = Path(settings.sheet_path)
    return path if path.is_absolute() else settings.root / path


def _mapping_path(settings: Settings) -> Path:
    return settings.root / "config" / "column_mapping.yaml"


def _recent_rows(path: Path, sheet_name: str, limit: int) -> list[dict[str, Any]]:
    wb = load_workbook(path, data_only=False)
    try:
        ws = wb[sheet_name] if sheet_name else wb.active
    except KeyError as exc:
        raise LedgerError(f"工作表不存在: {sheet_name}") from exc
    first_row = next(ws.iter_rows(min_row=1, max_row=1), None)
    headers = [cell.value for cell in first_row] if first_row else []
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    if limit > 0:
        rows = rows[-limit:]
    result: list[dict[str, Any]] = []
    for values in rows:
        if all(value is None for value in values):
            continue
        result.append(
            {
                (str(header).strip() if header is not None else str(i)): value
                for i, (header, value) in enumerate(zip(headers, values))
            }
        )
    return result


def build_registry(ctx: ToolContext) -> ToolRegistry:
    registry = ToolRegistry()
    settings = ctx.settings
    mapping = load_mapping(_mapping_path(settings))
    sheet_path = _sheet_path(settings)

    @registry.register(
        "parse_invoice",
        "对指定图片（image_id）跑 OCR 与结构化抽取，返回 {record, ocr_text, error}；只读，不写台账。",
        ParseInvoiceArgs,
    )
    def parse_invoice(args: ParseInvoiceArgs) -> str:
        uploads_dir = Path(ctx.settings.uploads_dir)
        matches = sorted(uploads_dir.glob(f"{args.image_id}.*"))
        if not matches:
            return _json({"error": f"图片不存在: {args.image_id}"})
        try:
            image_path = matches[0]
            ocr_text = "\n".join(ctx.ocr.recognize(image_path))
            result = extract_invoice(ocr_text, ctx.provider)
            return _json(
                {
                    "record": result.record.model_dump(mode="json"),
                    "ocr_text": ocr_text[:4000],
                    "error": result.error,
                }
            )
        except Exception as exc:
            return _json({"error": f"解析失败: {exc}"})

    @registry.register(
        "find_invoice",
        "按发票代码/号码在台账中查重，返回 {exists, row}；只读。",
        FindInvoiceArgs,
    )
    def find_invoice(args: FindInvoiceArgs) -> str:
        try:
            found = find_existing(
                sheet_path,
                mapping,
                args.invoice_code,
                args.invoice_number,
                settings.sheet_name,
            )
        except LedgerError as exc:
            return _json({"error": str(exc)})
        if found is None:
            return _json({"exists": False})
        return _json({"exists": True, "row": found})

    @registry.register(
        "list_recent_invoices",
        "查看台账最近写入的发票行，返回 {rows}；只读。",
        ListArgs,
    )
    def list_recent_invoices(args: ListArgs) -> str:
        try:
            rows = _recent_rows(sheet_path, settings.sheet_name, args.limit)
        except (LedgerError, FileNotFoundError) as exc:
            return _json({"error": str(exc)})
        return _json({"rows": rows})

    @registry.register(
        "append_invoice",
        "把一条发票记录追加到台账。需要用户确认：工具返回 pending_confirmation 时停止，不要重复调用。",
        InvoiceRecord,
        requires_confirmation=True,
    )
    def append_invoice(record: InvoiceRecord) -> str:
        try:
            find_existing(
                sheet_path,
                mapping,
                record.invoice_code,
                record.invoice_number,
                settings.sheet_name,
            )
            result = append_record(
                sheet_path,
                mapping,
                record,
                settings.backups_dir,
                settings.sheet_name,
            )
        except LedgerError as exc:
            return _json({"error": str(exc)})
        return _json(
            {
                "status": result.status,
                "row": result.row,
                "message": result.message,
            }
        )

    return registry
