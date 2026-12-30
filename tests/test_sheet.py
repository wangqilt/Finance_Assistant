import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference

from backend.invoice.schema import InvoiceRecord
from backend.invoice.sheet import (
    LedgerError,
    append_record,
    audit_workbook,
    load_mapping,
)
from conftest import _add_bar_chart, _default_mapping_file, _make_ledger


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "l.xlsx"
    _make_ledger(path)
    return path


@pytest.fixture
def mapping(tmp_path):
    return load_mapping(_default_mapping_file(tmp_path))


def test_audit_reports_merged_cells_and_formulas_as_warnings(tmp_path):
    p = tmp_path / "l.xlsx"
    _make_ledger(p)
    wb = load_workbook(p)
    ws = wb.active
    ws.merge_cells("A2:B2")
    ws["C2"] = "=TODAY()"
    wb.save(p)
    a = audit_workbook(p)
    assert a.has_merged_cells and a.has_formulas
    assert a.blocked_reasons == [] and a.warnings


def test_audit_blocks_on_charts(tmp_path):
    p = tmp_path / "l.xlsx"
    _make_ledger(p)
    wb = load_workbook(p)
    ws = wb.active
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=5, min_row=1, max_row=2))
    ws.add_chart(chart, "I2")
    wb.save(p)
    a = audit_workbook(p)
    assert a.has_charts and any("图表" in r for r in a.blocked_reasons)


def test_load_mapping_rejects_unknown_field(tmp_path):
    p = tmp_path / "m.yaml"
    p.write_text("invoice_number: 发票号码\nfoo: 列\n", encoding="utf-8")
    with pytest.raises(LedgerError, match="foo"):
        load_mapping(p)


def test_append_record_writes_only_mapped_columns_and_backs_up(tmp_path, mapping):
    ledger_path = tmp_path / "l.xlsx"
    _make_ledger(ledger_path)
    backups = tmp_path / "bk"
    rec = InvoiceRecord(invoice_number="123", invoice_code="044", seller_name="某公司",
                        amount_excl_tax="100", tax_amount="13", total="113", buyer_name="不该写入")
    res = append_record(ledger_path, mapping, rec, backups)
    assert res.status == "written" and res.row == 2
    ws = load_workbook(ledger_path).active
    assert [c.value for c in ws[2]] == ["123", "044", None, "某公司", 100, 13, 113]
    assert ws["C2"].value is None                      # 未映射的 issue_date 不写
    assert list(backups.glob("l-*.xlsx"))              # 备份存在


def test_append_record_rejects_duplicate(tmp_path, mapping):
    # Review Focus 2
    ledger_path = tmp_path / "l.xlsx"
    _make_ledger(ledger_path, rows=[["123", "044", None, "某公司", 100, 13, 113]])
    res = append_record(ledger_path, mapping, InvoiceRecord(invoice_number="123", invoice_code="044"), tmp_path / "bk")
    assert res.status == "duplicate" and res.row == 2
    assert load_workbook(ledger_path).active.max_row == 2   # 没有新增行


def test_append_record_rejects_missing_invoice_number(tmp_path, ledger, mapping):
    # Review Focus 1
    with pytest.raises(LedgerError, match="发票号码"):
        append_record(ledger, mapping, InvoiceRecord(seller_name="某公司"), tmp_path / "bk")


def test_append_refuses_when_audit_blocked(tmp_path, ledger, mapping):
    # Review Focus 3：有图表就不写，原文件不变
    _add_bar_chart(ledger)
    with pytest.raises(LedgerError, match="图表|拒绝"):
        append_record(ledger, mapping, InvoiceRecord(invoice_number="9", invoice_code="0"), tmp_path / "bk")
    assert load_workbook(ledger).active["A1"].value == "发票号码"   # 表头未动
    assert load_workbook(ledger).active.max_row == 1


def test_duplicate_without_code_matches_number_only(tmp_path, mapping):
    # 全电发票无代码：("" , number) 与 (None, number) 视为同一张
    ledger_path = tmp_path / "l.xlsx"
    _make_ledger(ledger_path, rows=[["123", None, None, "某公司", 100, 13, 113]])
    res = append_record(ledger_path, mapping, InvoiceRecord(invoice_number="123", invoice_code=None), tmp_path / "bk")
    assert res.status == "duplicate"
    assert load_workbook(ledger_path).active.max_row == 2
