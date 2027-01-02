from pathlib import Path

import pytest

from backend.config import ConfigError, load_settings, write_local_overrides


def _write_minimal_config(root: Path) -> None:
    config_dir = root / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "config.toml").write_text(
        """
[active]
profile = "deepseek"

[profiles.deepseek]
base_url = "https://api.deepseek.com/v1"
model = "deepseek-chat"
api_key_env = "DEEPSEEK_API_KEY"
location = "cloud"

[profiles.ollama]
base_url = "http://localhost:11434/v1"
model = "qwen2.5:7b"
api_key_env = ""
location = "local"

[privacy]
mode = "cloud_text"

[sheet]
path = "D:/财务/发票台账.xlsx"
sheet_name = ""
header_row = 1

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


def test_load_settings_reads_base_config(tmp_path):
    _write_minimal_config(tmp_path)
    s = load_settings(tmp_path)
    assert s.active_profile == "deepseek"
    assert s.profile().model == "deepseek-chat"
    assert s.profile().location == "cloud"
    assert s.privacy_mode == "cloud_text"
    assert s.max_turns == 8


def test_local_overlay_overrides_profile_and_sheet_path(tmp_path):
    _write_minimal_config(tmp_path)
    (tmp_path / "config/config.local.toml").write_text(
        '[active]\nprofile = "ollama"\n[sheet]\npath = "D:/另一台/台账.xlsx"\n', encoding="utf-8")
    s = load_settings(tmp_path)
    assert s.active_profile == "ollama"
    assert s.sheet_path == "D:/另一台/台账.xlsx"
    assert set(s.profiles) >= {"deepseek", "ollama"}   # 覆盖不丢基础 profiles


def test_cloud_profile_rejected_in_local_only_mode(tmp_path):
    _write_minimal_config(tmp_path)
    (tmp_path / "config/config.local.toml").write_text('[privacy]\nmode = "local_only"\n', encoding="utf-8")
    s = load_settings(tmp_path)
    with pytest.raises(ConfigError, match="local_only"):
        s.check_privacy()


def test_cloud_image_mode_rejected_in_v1(tmp_path):
    _write_minimal_config(tmp_path)
    (tmp_path / "config/config.local.toml").write_text('[privacy]\nmode = "cloud_image"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="cloud_image"):
        load_settings(tmp_path).check_privacy()


def test_api_key_env_wins_over_secrets_file(tmp_path, monkeypatch):
    _write_minimal_config(tmp_path)
    (tmp_path / "config/secrets.env").write_text("DEEPSEEK_API_KEY=from-file\n", encoding="utf-8")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "from-env")
    assert load_settings(tmp_path).api_key() == "from-env"


def test_missing_api_key_raises(tmp_path, monkeypatch):
    _write_minimal_config(tmp_path)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="DEEPSEEK_API_KEY"):
        load_settings(tmp_path).api_key()


def test_write_local_overrides_merges_existing_keys(tmp_path):
    (tmp_path / "config").mkdir()
    write_local_overrides(tmp_path, {"active": {"profile": "ollama"}})
    write_local_overrides(tmp_path, {"sheet": {"path": "D:/x.xlsx"}})
    text = (tmp_path / "config/config.local.toml").read_text(encoding="utf-8")
    assert "[active]" in text and "[sheet]" in text


def test_switch_preserves_custom_local_model(tmp_path):
    _write_minimal_config(tmp_path)
    (tmp_path / "config/config.local.toml").write_text(
        '[profiles.ollama]\nmodel = "my-local-model"\n', encoding="utf-8")
    write_local_overrides(tmp_path, {"active": {"profile": "ollama"}})
    assert load_settings(tmp_path).profile().model == "my-local-model"


@pytest.mark.parametrize("override", [
    "[sheet]\nheader_row = 0", "[mobile]\nport = 70000", "[agent]\nmax_turns = -1",
    "[mobile]\nenabled = 'false'", "[active\nprofile = 'ollama'",
])
def test_invalid_local_settings_report_config_error(tmp_path, override):
    _write_minimal_config(tmp_path)
    (tmp_path / "config/config.local.toml").write_text(override, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(tmp_path)
