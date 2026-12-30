from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_SUBDIRS = ("uploads", "inbox", "sessions", "backups", "eval")
CONFIG_TEMPLATES = ("config.toml", "column_mapping.yaml", "secrets.env.example")


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def get_app_root() -> Path:
    env_value = os.environ.get("FINANCE_ASSISTANT_HOME", "").strip()
    if env_value:
        return Path(env_value).expanduser().resolve()
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return PROJECT_ROOT


def get_resource_root() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", str(Path(sys.executable).resolve().parent)))
    return PROJECT_ROOT


def resource_path(*parts: str) -> Path:
    return get_resource_root().joinpath(*parts)


def ensure_user_layout(root: Path | None = None) -> None:
    root = Path(root) if root is not None else get_app_root()
    (root / "config").mkdir(parents=True, exist_ok=True)
    for subdir in DATA_SUBDIRS:
        (root / "data" / subdir).mkdir(parents=True, exist_ok=True)
    for name in CONFIG_TEMPLATES:
        target = root / "config" / name
        if target.exists():
            continue
        source = resource_path("config", name)
        if source.exists():
            shutil.copy2(source, target)
