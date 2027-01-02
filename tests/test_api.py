from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import load_settings
from backend.main import create_app
from conftest import _default_mapping_file


def _settings(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    sheet_path = str(tmp_path / "l.xlsx").replace("\\", "/")
    (config_dir / "config.toml").write_text(
        f"""
[active]
profile = "deepseek"

[profiles.deepseek]
base_url = "http://h/v1"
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
path = "{sheet_path}"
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
    (config_dir / "secrets.env").write_text("DEEPSEEK_API_KEY=test-key\n", encoding="utf-8")
    (config_dir / "column_mapping.yaml").write_text(
        _default_mapping_file(tmp_path).read_text(encoding="utf-8"), encoding="utf-8"
    )
    return load_settings(tmp_path)


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(settings=_settings(tmp_path)))


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_get_settings_shows_active_profile(client):
    data = client.get("/api/settings").json()
    assert data["profile"] == "deepseek" and data["location"] == "cloud"
    assert data["privacy_mode"] == "cloud_text"


def test_switch_profile_writes_local_config(client, tmp_path):
    r = client.post("/api/settings/profile", json={"profile": "ollama"})
    assert r.json()["profile"] == "ollama"
    assert "ollama" in (tmp_path / "config/config.local.toml").read_text(encoding="utf-8")


def test_switch_to_unknown_profile_returns_400(client):
    assert client.post("/api/settings/profile", json={"profile": "nope"}).status_code == 400


def test_upload_saves_file_and_returns_image_id(client, tmp_path):
    files = {"file": ("发票.jpg", b"fake-bytes", "image/jpeg")}
    data = client.post("/api/uploads", files=files).json()
    assert data["filename"] == "发票.jpg"
    assert (tmp_path / "data/uploads" / f"{data['image_id']}.jpg").exists()


def test_upload_rejects_non_image_suffix(client):
    files = {"file": ("x.exe", b"MZ", "application/octet-stream")}
    assert client.post("/api/uploads", files=files).status_code == 400


def test_empty_image_is_rejected_before_saving(client, tmp_path):
    response = client.post("/api/uploads", files={"file": ("empty.jpg", b"", "image/jpeg")})
    assert response.status_code == 400
    assert not list((tmp_path / "data/uploads").glob("*.jpg"))


def test_create_and_list_sessions(client):
    sid = client.post("/api/sessions", json={"title": "12月发票"}).json()["session_id"]
    assert client.get("/api/sessions").json()["sessions"][0]["id"] == sid
