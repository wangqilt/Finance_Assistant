import json
from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook

from backend.agent.session import SessionStore
from backend.agent.tools import ToolError
from backend.config import Profile, Settings
from backend.invoice.ocr import CachedOcrEngine
from backend.invoice.tools import ToolContext, build_registry
from backend.providers.openai_compat import ChatReply
from conftest import FakeEngine, ScriptedProvider, _default_mapping_file, _make_ledger

GOOD = json.dumps({"invoice_number": "12345678", "total": "113.00"})


def _ctx(tmp_path, ocr_text="发票号码 12345678"):
    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    (uploads / "img1.jpg").write_bytes(b"fake")

    ledger = tmp_path / "l.xlsx"
    _make_ledger(ledger, rows=[["123", "044", None, "某公司", 100, 13, 113]])

    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "column_mapping.yaml").write_text(
        _default_mapping_file(tmp_path).read_text(encoding="utf-8"), encoding="utf-8"
    )

    settings = Settings(
        root=tmp_path,
        active_profile="deepseek",
        profiles={
            "deepseek": Profile(
                base_url="http://h/v1",
                model="deepseek-chat",
                api_key_env="DEEPSEEK_API_KEY",
                location="cloud",
            )
        },
        privacy_mode="cloud_text",
        sheet_path=str(ledger),
        sheet_name="",
        header_row=1,
        max_turns=8,
        sessions_dir=tmp_path / "sessions",
        uploads_dir=uploads,
        backups_dir=tmp_path / "backups",
        eval_dir=tmp_path / "eval",
    )
    ctx = ToolContext(
        settings=settings,
        provider=ScriptedProvider([ChatReply(GOOD, [], {})]),
        ocr=CachedOcrEngine(FakeEngine([ocr_text]), tmp_path / "cache"),
        sessions=SessionStore(tmp_path / "sessions"),
    )
    return ctx, build_registry(ctx)


def test_parse_invoice_returns_record_and_ocr_text(tmp_path):
    ctx, reg = _ctx(tmp_path, ocr_text="发票号码 12345678")
    out = json.loads(reg.execute("parse_invoice", '{"image_id": "img1"}').content)
    assert out["record"]["invoice_number"] == "12345678"
    assert "12345678" in out["ocr_text"]


def test_parse_invoice_unknown_image_reports_error(tmp_path):
    ctx, reg = _ctx(tmp_path)
    out = json.loads(reg.execute("parse_invoice", '{"image_id": "nope"}').content)
    assert out["error"] and "图片" in out["error"]


def test_append_invoice_requires_confirmation_and_writes_nothing(tmp_path):
    ctx, reg = _ctx(tmp_path)
    res = reg.execute("append_invoice", '{"invoice_number": "123", "invoice_code": "044"}', tool_call_id="c1")
    assert res.pending is not None
    assert load_workbook(ctx.settings.sheet_path).active.max_row == 2  # 表头 + 预置行


def test_execute_confirmed_writes_row(tmp_path):
    ctx, reg = _ctx(tmp_path)
    reg.execute("append_invoice", '{"invoice_number": "456", "invoice_code": "045"}', tool_call_id="c1")
    out = json.loads(reg.execute_confirmed("append_invoice",
        {"invoice_number": "456", "invoice_code": "045", "seller_name": "某公司"}).content)
    assert out["status"] == "written"
    assert load_workbook(ctx.settings.sheet_path).active.max_row == 3


def test_duplicate_returns_duplicate_message(tmp_path):
    # Review Focus 2
    ctx, reg = _ctx(tmp_path)
    out = json.loads(reg.execute_confirmed("append_invoice", {"invoice_number": "123", "invoice_code": "044"}).content)
    assert out["status"] == "duplicate"


def test_find_invoice_and_list_recent(tmp_path):
    ctx, reg = _ctx(tmp_path)
    assert json.loads(reg.execute("find_invoice", '{"invoice_number": "123", "invoice_code": "044"}').content)["exists"] is True
    assert len(json.loads(reg.execute("list_recent_invoices", '{"limit": 3}').content)["rows"]) >= 1


def test_excel_dates_and_header_row_are_consistent_across_tools(tmp_path):
    ctx, _ = _ctx(tmp_path)
    wb = load_workbook(ctx.settings.sheet_path)
    ws = wb.active
    ws.insert_rows(1)
    ws["A1"] = "发票清单"
    ws["C3"] = datetime(2026, 12, 2)
    ws["A4"].number_format = "0"
    wb.save(ctx.settings.sheet_path)
    ctx.settings.header_row = 2
    reg = build_registry(ctx)
    recent = json.loads(reg.execute("list_recent_invoices", {"limit": 1}).content)
    assert recent["rows"][0]["开票日期"].startswith("2026-12-02")
    args = {"invoice_number": "123", "invoice_code": "044"}
    assert json.loads(reg.execute("find_invoice", args).content)["row"] == recent["rows"][0]
    assert json.loads(reg.execute_confirmed("append_invoice", args).content)["status"] == "duplicate"
    with pytest.raises(ToolError):
        reg.execute("list_recent_invoices", {"limit": 0})
