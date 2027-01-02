import sys

import pytest

from scripts import build_exe
from scripts.build_exe import build_command, missing_prereqs


def test_missing_prereqs_reports_missing_frontend(tmp_path):
    errs = missing_prereqs(tmp_path)
    assert any("frontend/dist" in e for e in errs)
    assert any("config.toml" in e for e in errs)
    assert any("m.html" in e for e in errs)


def test_missing_prereqs_empty_when_all_present(tmp_path):
    for rel in [
        "frontend/dist/index.html",
        "backend/static/m.html",
        "config/config.toml",
        "config/column_mapping.yaml",
        "config/secrets.env.example",
    ]:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
    assert missing_prereqs(tmp_path) == []


def test_build_command_shape(tmp_path):
    cmd = build_command(
        sys.executable,
        tmp_path / "FinanceAssistant.spec",
        tmp_path / "release",
        tmp_path / "build",
    )
    assert cmd[:3] == [sys.executable, "-m", "PyInstaller"]
    assert "--distpath" in cmd and str(tmp_path / "release") in cmd
    assert "--workpath" in cmd and str(tmp_path / "build") in cmd
    assert str(tmp_path / "FinanceAssistant.spec") in cmd


@pytest.mark.parametrize("entry", ["config", "data", "模拟台账.xlsx"])
def test_build_refuses_to_replace_used_portable_directory(tmp_path, monkeypatch, capsys, entry):
    monkeypatch.setattr(build_exe, "__file__", str(tmp_path / "scripts" / "build_exe.py"))
    monkeypatch.setattr(build_exe, "missing_prereqs", lambda root: [])
    monkeypatch.setattr(build_exe.subprocess, "run", lambda *a, **k: pytest.fail("不应覆盖使用中的发布目录"))
    release = tmp_path / "release" / "FinanceAssistant"
    release.mkdir(parents=True)
    if entry.endswith(".xlsx"):
        (release / entry).touch()
    else:
        (release / entry).mkdir()
    assert build_exe.main([]) == 1
    assert "备份" in capsys.readouterr().err
