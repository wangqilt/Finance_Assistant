import pytest

from backend.invoice.sheet import audit_workbook
from conftest import _add_bar_chart, _make_ledger
from scripts.inspect_sheet import format_audit, main


@pytest.fixture
def ledger_with_chart(tmp_path):
    path = tmp_path / "l.xlsx"
    _make_ledger(path)
    _add_bar_chart(path)
    return path


def test_format_audit_lists_blocked_reasons_and_warnings(tmp_path, ledger_with_chart):
    text = format_audit(ledger_with_chart, audit_workbook(ledger_with_chart))
    assert "图表" in text and "拒绝" in text


def test_main_returns_2_when_blocked(ledger_with_chart):
    assert main(["--path", str(ledger_with_chart)]) == 2


def test_main_returns_0_for_plain_ledger(tmp_path):
    p = tmp_path / "l.xlsx"
    _make_ledger(p)
    assert main(["--path", str(p)]) == 0


def test_configured_relative_ledger_is_relative_to_app_root(tmp_path, monkeypatch):
    monkeypatch.setenv("FINANCE_ASSISTANT_HOME", str(tmp_path))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/config.toml").write_text(
        '[active]\nprofile="local"\n[profiles.local]\nbase_url="http://localhost/v1"\n'
        'model="demo"\nlocation="local"\n[privacy]\nmode="local_only"\n'
        '[sheet]\npath="demo-relative.xlsx"\n', encoding="utf-8")
    _make_ledger(tmp_path / "demo-relative.xlsx")
    assert main([]) == 0
