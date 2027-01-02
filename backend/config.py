from __future__ import annotations

import copy
import json
import os
import re
import tomllib
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, StrictBool, ValidationError

from backend.paths import get_app_root


class ConfigError(Exception):
    """配置错误：路径、profile、隐私模式或密钥不满足要求。"""


class Profile(BaseModel):
    base_url: str
    model: str
    api_key_env: str = ""
    location: Literal["cloud", "local"]


class Settings(BaseModel):
    root: Path
    active_profile: str
    profiles: dict[str, Profile]
    privacy_mode: Literal["local_only", "cloud_text", "cloud_image"]
    sheet_path: str
    sheet_name: str
    header_row: int = Field(ge=1, le=1048576, strict=True)
    max_turns: int = Field(ge=1, strict=True)
    sessions_dir: Path
    uploads_dir: Path
    backups_dir: Path
    eval_dir: Path
    mobile_enabled: StrictBool = False
    mobile_host: str = "127.0.0.1"
    mobile_port: int = Field(default=8000, ge=1, le=65535, strict=True)
    inbox_dir: Path = Path("data/inbox")

    @property
    def ledger_path(self) -> Path:
        return self.root / self.sheet_path

    def profile(self) -> Profile:
        try:
            return self.profiles[self.active_profile]
        except KeyError as exc:
            raise ConfigError(f"未知 profile: {self.active_profile}") from exc

    def api_key(self) -> str:
        env_name = self.profile().api_key_env
        if not env_name:
            return ""

        env_value = os.environ.get(env_name, "").strip()
        if env_value:
            return env_value

        secrets_path = self.root / "config" / "secrets.env"
        if secrets_path.exists():
            for raw_line in secrets_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                if key.strip() != env_name:
                    continue
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                if value:
                    return value

        raise ConfigError(
            f"缺少 API Key：请设置环境变量 {env_name} 或在 config/secrets.env 中配置"
        )

    def check_privacy(self) -> None:
        if self.privacy_mode == "cloud_image":
            raise ConfigError("v1 未实现 cloud_image 模式")

        if self.privacy_mode == "local_only":
            profile = self.profile()
            if profile.location == "cloud":
                raise ConfigError(
                    f"profile '{self.active_profile}' 是云端，local_only 模式下不可用"
                )


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"无法读取配置 {path.name}：{exc}") from exc


def _resolve_dir(root: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else root / path


def load_settings(root: Path | None = None) -> Settings:
    root = Path(root).resolve() if root is not None else get_app_root()

    base = _read_toml(root / "config" / "config.toml")
    if not base:
        raise ConfigError(f"找不到配置文件: {root / 'config' / 'config.toml'}")
    local = _read_toml(root / "config" / "config.local.toml")
    merged = _deep_merge(base, local)

    for section in ("active", "profiles", "privacy", "sheet", "agent", "storage", "mobile"):
        if not isinstance(merged.get(section, {}), dict):
            raise ConfigError(f"配置 [{section}] 必须是表")
    try:
        sheet = merged.get("sheet", {})
        agent = merged.get("agent", {})
        storage = merged.get("storage", {})
        mobile_section = merged.get("mobile", {})
        mobile_enabled = mobile_section.get("enabled", False)
        return Settings(
            root=root,
            active_profile=merged["active"]["profile"],
            profiles=merged["profiles"],
            privacy_mode=merged["privacy"]["mode"],
            sheet_path=sheet.get("path", ""),
            sheet_name=sheet.get("sheet_name", ""),
            header_row=sheet.get("header_row", 1),
            max_turns=agent.get("max_turns", 8),
            sessions_dir=_resolve_dir(root, storage.get("sessions_dir", "data/sessions")),
            uploads_dir=_resolve_dir(root, storage.get("uploads_dir", "data/uploads")),
            backups_dir=_resolve_dir(root, storage.get("backups_dir", "data/backups")),
            eval_dir=_resolve_dir(root, storage.get("eval_dir", "data/eval")),
            mobile_enabled=mobile_enabled,
            mobile_host=mobile_section.get("host", "0.0.0.0" if mobile_enabled else "127.0.0.1"),
            mobile_port=mobile_section.get("port", 8000),
            inbox_dir=_resolve_dir(root, storage.get("inbox_dir", "data/inbox")),
        )
    except (KeyError, TypeError, ValidationError) as exc:
        raise ConfigError(f"配置缺少必需字段或值无效: {exc}") from exc


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_key(key: str) -> str:
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else _toml_string(key)


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, Path):
        return _toml_string(str(value))
    if isinstance(value, str):
        return _toml_string(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    raise TypeError(f"无法写入 TOML 的值类型: {type(value).__name__}")


def _dump_toml(data: dict[str, Any], prefix: str = "") -> str:
    lines: list[str] = []

    for key, value in data.items():
        if not isinstance(value, dict):
            lines.append(f"{_toml_key(key)} = {_toml_value(value)}")

    for section, values in data.items():
        if not isinstance(values, dict):
            continue
        if lines:
            lines.append("")
        name = prefix + _toml_key(section)
        lines.append(f"[{name}]")
        lines.append(_dump_toml(values, name + ".").rstrip())

    return "\n".join(lines).rstrip() + "\n"


def write_local_overrides(root: Path, patch: dict[str, Any]) -> None:
    root = Path(root)
    config_dir = root / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "config.local.toml"

    existing = _deep_merge(_read_toml(path), patch)
    temp = path.with_suffix(".toml.tmp")
    try:
        temp.write_text(_dump_toml(existing), encoding="utf-8")
        temp.replace(path)
    except (OSError, TypeError) as exc:
        raise ConfigError(f"保存本地配置失败：{exc}") from exc
