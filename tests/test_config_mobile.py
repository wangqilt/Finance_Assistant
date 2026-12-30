from pathlib import Path

from backend.config import load_settings


def _write_config(root: Path, *, mobile: str = "", storage_extra: str = "") -> None:
    (root / "config").mkdir(parents=True, exist_ok=True)
    text = '''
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
''' + storage_extra + "\n" + mobile
    (root / "config/config.toml").write_text(text, encoding="utf-8")


def test_mobile_settings_defaults_when_section_absent(tmp_path):
    _write_config(tmp_path)
    s = load_settings(tmp_path)
    assert s.mobile_enabled is False
    assert s.mobile_host == "127.0.0.1"
    assert s.mobile_port == 8000
    assert s.inbox_dir == tmp_path / "data/inbox"


def test_mobile_settings_and_inbox_dir_read_from_config(tmp_path):
    _write_config(tmp_path,
                  mobile='[mobile]\nenabled = true\nhost = "0.0.0.0"\nport = 8123\n',
                  storage_extra='inbox_dir = "data/custom_inbox"\n')
    s = load_settings(tmp_path)
    assert s.mobile_enabled is True
    assert s.mobile_host == "0.0.0.0"
    assert s.mobile_port == 8123
    assert s.inbox_dir == tmp_path / "data/custom_inbox"


def test_local_overlay_overrides_only_mobile_host(tmp_path):
    _write_config(tmp_path, mobile='[mobile]\nenabled = true\nhost = "0.0.0.0"\nport = 8123\n')
    (tmp_path / "config/config.local.toml").write_text('[mobile]\nhost = "192.168.1.9"\n', encoding="utf-8")
    s = load_settings(tmp_path)
    assert s.mobile_enabled is True and s.mobile_port == 8123
    assert s.mobile_host == "192.168.1.9"
