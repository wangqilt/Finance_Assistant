from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel

from backend.agent.session import SessionStore
from backend.config import ConfigError, Settings, load_settings, write_local_overrides
from backend.invoice.ocr import CachedOcrEngine, OcrEngine, RapidOcrEngine
from backend.invoice.tools import ToolContext, build_registry
from backend.providers.openai_compat import OpenAICompatProvider

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


class _LazyOcr:
    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self._engine: OcrEngine | None = None

    def recognize(self, image_path: Path) -> list[str]:
        if self._engine is None:
            self._engine = CachedOcrEngine(RapidOcrEngine(), self.cache_dir)
        return self._engine.recognize(image_path)


class ProfileBody(BaseModel):
    profile: str


class SessionBody(BaseModel):
    title: str = ""


def _build_provider(settings: Settings) -> OpenAICompatProvider:
    profile = settings.profile()
    return OpenAICompatProvider(
        base_url=profile.base_url,
        api_key=settings.api_key(),
        model=profile.model,
    )


def _settings_payload(settings: Settings) -> dict[str, Any]:
    profile = settings.profile()
    return {
        "profile": settings.active_profile,
        "location": profile.location,
        "model": profile.model,
        "privacy_mode": settings.privacy_mode,
        "sheet_path": settings.sheet_path,
        "profiles": [
            {"name": name, "location": item.location, "model": item.model}
            for name, item in settings.profiles.items()
        ],
    }


def create_app(settings: Settings | None = None, provider: Any | None = None) -> FastAPI:
    settings = settings if settings is not None else load_settings()
    settings.check_privacy()
    provider = provider if provider is not None else _build_provider(settings)

    sessions = SessionStore(settings.sessions_dir)
    ocr = _LazyOcr(settings.uploads_dir.parent / "ocr_cache")
    registry = build_registry(
        ToolContext(settings=settings, provider=provider, ocr=ocr, sessions=sessions)
    )

    app = FastAPI(title="财务小助手")
    app.state.settings = settings
    app.state.provider = provider
    app.state.ocr = ocr
    app.state.sessions = sessions
    app.state.registry = registry
    app.state.pending = {}

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "profile": app.state.settings.active_profile}

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return _settings_payload(app.state.settings)

    @app.post("/api/settings/profile")
    def switch_profile(body: ProfileBody) -> dict[str, Any]:
        current: Settings = app.state.settings
        if body.profile not in current.profiles:
            raise HTTPException(status_code=400, detail=f"未知 profile: {body.profile}")

        local_path = current.root / "config" / "config.local.toml"
        old_content = local_path.read_text(encoding="utf-8") if local_path.exists() else None
        try:
            write_local_overrides(current.root, {"active": {"profile": body.profile}})
            new_settings = load_settings(current.root)
            new_settings.check_privacy()
            new_provider = _build_provider(new_settings)
        except ConfigError as exc:
            if old_content is None:
                local_path.unlink(missing_ok=True)
            else:
                local_path.write_text(old_content, encoding="utf-8")
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        app.state.settings = new_settings
        app.state.provider = new_provider
        app.state.registry = build_registry(
            ToolContext(
                settings=new_settings,
                provider=new_provider,
                ocr=app.state.ocr,
                sessions=app.state.sessions,
            )
        )
        return _settings_payload(new_settings)

    @app.post("/api/uploads")
    def upload(file: UploadFile = File(...)) -> dict[str, str]:
        filename = file.filename or "upload"
        suffix = Path(filename).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(status_code=400, detail=f"不支持的图片类型: {suffix or '(无后缀)'}")
        content = file.file.read()
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="图片大小超过 20MB 限制")
        image_id = uuid.uuid4().hex
        uploads_dir = app.state.settings.uploads_dir
        uploads_dir.mkdir(parents=True, exist_ok=True)
        (uploads_dir / f"{image_id}{suffix}").write_bytes(content)
        return {"image_id": image_id, "filename": filename}

    @app.get("/api/sessions")
    def list_sessions() -> dict[str, Any]:
        return {"sessions": app.state.sessions.list()}

    @app.post("/api/sessions")
    def create_session(body: SessionBody) -> dict[str, str]:
        title = body.title.strip() or datetime.now().strftime("%Y-%m-%d %H:%M 会话")
        current: Settings = app.state.settings
        session_id = app.state.sessions.create(
            title, current.active_profile, current.profile().model
        )
        return {"session_id": session_id}

    @app.get("/api/sessions/{session_id}/messages")
    def get_messages(session_id: str) -> dict[str, Any]:
        try:
            messages = app.state.sessions.messages(session_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="会话不存在") from exc
        return {"messages": messages}

    return app


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=8000)
