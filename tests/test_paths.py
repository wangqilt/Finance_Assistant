import sys
from pathlib import Path

from backend.config import load_settings
from backend.paths import ensure_user_layout, get_app_root, resource_path


def _write_config(root: Path) -> None:
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "config/config.toml").write_text(
        """
[active]
profile = "deepseek"

[profiles.deepseek]
base_url = "http://h/v1"
model = "deepseek-chat"
api_key_env = "DEEPSEEK_API_KEY"
location = "cloud"

[privacy]
mode = "cloud_text"

[sheet]
path = "l.xlsx"

[agent]
max_turns = 8

[storage]
sessions_dir = "data/sessions"
uploads_dir = "data/uploads"
backups_dir = "data/backups"
eval_dir = "data/eval"
""",
        encoding="utf-8",
    )


def test_app_root_dev_defaults_to_repo(monkeypatch):
    monkeypatch.delenv("FINANCE_ASSISTANT_HOME", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert get_app_root() == Path(__file__).resolve().parents[1]


def test_app_root_prefers_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("FINANCE_ASSISTANT_HOME", str(tmp_path / "home"))
    assert get_app_root() == (tmp_path / "home").resolve()


def test_app_root_frozen_uses_executable_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("FINANCE_ASSISTANT_HOME", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "FinanceAssistant.exe"))
    assert get_app_root() == tmp_path


def test_resource_path_uses_meipass_when_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "mei"), raising=False)
    assert resource_path("backend", "static", "m.html") == tmp_path / "mei" / "backend" / "static" / "m.html"


def test_ensure_user_layout_seeds_missing_and_keeps_existing(tmp_path, monkeypatch):
    res = tmp_path / "res"
    (res / "config").mkdir(parents=True)
    (res / "config/config.toml").write_text("base", encoding="utf-8")
    (res / "config/column_mapping.yaml").write_text("invoice_number: 发票号码\n", encoding="utf-8")
    (res / "config/secrets.env.example").write_text("DEEPSEEK_API_KEY=\n", encoding="utf-8")
    monkeypatch.setattr("backend.paths.get_resource_root", lambda: res)
    root = tmp_path / "home"
    (root / "config").mkdir(parents=True)
    (root / "config/config.toml").write_text("mine", encoding="utf-8")
    ensure_user_layout(root)
    assert (root / "config/config.toml").read_text(encoding="utf-8") == "mine"
    assert (root / "config/column_mapping.yaml").read_text(encoding="utf-8") == "invoice_number: 发票号码\n"
    assert (root / "config/secrets.env.example").exists()
    for d in ["uploads", "inbox", "sessions", "backups", "eval"]:
        assert (root / "data" / d).is_dir()


def test_load_settings_default_root_uses_app_root(tmp_path, monkeypatch):
    _write_config(tmp_path)
    monkeypatch.setattr("backend.config.get_app_root", lambda: tmp_path)
    assert load_settings().root == tmp_path
