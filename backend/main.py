from __future__ import annotations

import json
import re
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import segno
import uvicorn
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from backend.agent.loop import AgentLoop
from backend.agent.session import SessionStore
from backend.agent.tools import ToolError
from backend.config import ConfigError, Settings, load_settings, write_local_overrides
from backend.inbox.store import InboxStore
from backend.inbox.worker import InboxProcessor, InboxWorker
from backend.invoice.ocr import CachedOcrEngine, OcrEngine, RapidOcrEngine
from backend.invoice.schema import InvoiceRecord
from backend.invoice.sheet import find_existing, load_mapping
from backend.invoice.tools import ToolContext, build_registry
from backend.mobile import (
    MobileAccess,
    get_lan_candidates,
    install_access_middleware,
    require_mobile_token,
    select_lan_ip,
)
from backend.paths import ensure_user_layout, get_app_root, resource_path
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


class ChatBody(BaseModel):
    text: str
    image_id: str | None = None


class ConfirmBody(BaseModel):
    action_id: str
    record: dict[str, Any] = Field(default_factory=dict)


class RejectBody(BaseModel):
    action_id: str


class InboxConfirmBody(BaseModel):
    record: dict[str, Any] = Field(default_factory=dict)


def build_handoff_markdown(messages: list[dict[str, Any]], provider: Any) -> str:
    recent = messages[-40:]
    lines: list[str] = []
    for message in recent:
        role = message.get("role", "?")
        content = message.get("content")
        if content:
            lines.append(f"{role}: {content}")
        tool_calls = message.get("tool_calls")
        if tool_calls:
            lines.append(f"{role} (tool_calls): {json.dumps(tool_calls, ensure_ascii=False)}")
    transcript = "\n".join(lines)
    prompt = f"""请只依据下面的会话内容，写一份中文交接摘要（Markdown），包含：
## 目标
## 已完成动作（写入了哪几张发票）
## 关键数据与文件路径
## 未决问题
## 下一步建议

只依据会话内容，不编造未发生的动作；没有信息的部分写「无」。

会话内容：
{transcript}
"""
    reply = provider.chat([{"role": "user", "content": prompt}], tools=None)
    return reply.content or ""


def _build_provider(settings: Settings) -> OpenAICompatProvider:
    profile = settings.profile()
    return OpenAICompatProvider(
        base_url=profile.base_url,
        api_key=settings.api_key(),
        model=profile.model,
    )


def _read_upload(file: UploadFile) -> tuple[str, str, bytes]:
    filename = file.filename or "upload"
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"不支持的图片类型: {suffix or '(无后缀)'}")
    content = file.file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="图片大小超过 20MB 限制")
    return filename, suffix, content


def _sheet_path(settings: Settings) -> Path:
    path = Path(settings.sheet_path)
    return path if path.is_absolute() else settings.root / path


def _settings_payload(settings: Settings) -> dict[str, Any]:
    profile = settings.profile()
    return {
        "profile": settings.active_profile,
        "location": profile.location,
        "model": profile.model,
        "privacy_mode": settings.privacy_mode,
        "sheet_path": settings.sheet_path,
        "mobile_enabled": settings.mobile_enabled,
        "profiles": [
            {"name": name, "location": item.location, "model": item.model}
            for name, item in settings.profiles.items()
        ],
    }


def create_app(
    settings: Settings | None = None,
    provider: Any | None = None,
    inbox_worker: Any | None = None,
) -> FastAPI:
    if settings is None:
        root = get_app_root()
        ensure_user_layout(root)
        settings = load_settings(root)
    settings.check_privacy()
    provider = provider if provider is not None else _build_provider(settings)

    sessions = SessionStore(settings.sessions_dir)
    ocr = _LazyOcr(settings.uploads_dir.parent / "ocr_cache")
    ctx = ToolContext(settings=settings, provider=provider, ocr=ocr, sessions=sessions)
    registry = build_registry(ctx)

    inbox_store = InboxStore(settings.inbox_dir)
    mapping = load_mapping(settings.root / "config" / "column_mapping.yaml")
    sheet_path = _sheet_path(settings)

    def duplicate_lookup(record):
        return find_existing(
            sheet_path,
            mapping,
            record.invoice_code,
            record.invoice_number,
            settings.sheet_name,
        )

    processor = InboxProcessor(provider, ocr, duplicate_lookup)
    worker = (
        inbox_worker
        if inbox_worker is not None
        else InboxWorker(inbox_store, settings.uploads_dir, processor)
    )
    mobile = MobileAccess(settings.mobile_port)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        app_instance.state.inbox.reset_stale()
        app_instance.state.inbox_worker.enqueue_pending()
        app_instance.state.inbox_worker.start()
        try:
            yield
        finally:
            app_instance.state.inbox_worker.stop()

    app = FastAPI(title="财务小助手", lifespan=lifespan)
    app.state.settings = settings
    app.state.provider = provider
    app.state.ocr = ocr
    app.state.sessions = sessions
    app.state.registry = registry
    app.state.pending = {}
    app.state.inbox = inbox_store
    app.state.inbox_worker = worker
    app.state.mobile = mobile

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
        filename, suffix, content = _read_upload(file)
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

    def _session_messages(session_id: str) -> list[dict[str, Any]]:
        try:
            return app.state.sessions.messages(session_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="会话不存在") from exc

    def _run_loop(session_id: str, messages: list[dict[str, Any]], before: int):
        current: Settings = app.state.settings
        loop = AgentLoop(
            app.state.provider,
            app.state.registry,
            max_turns=current.max_turns,
        )
        outcome = loop.run(messages)
        for entry in messages[before:]:
            app.state.sessions.append(session_id, entry)
        if outcome.pending is not None:
            app.state.pending[outcome.pending.action_id] = outcome.pending
        return outcome

    @app.post("/api/sessions/{session_id}/chat")
    def chat(session_id: str, body: ChatBody) -> dict[str, Any]:
        messages = _session_messages(session_id)
        before = len(messages)
        content = body.text
        if body.image_id:
            content = f"（图片 image_id={body.image_id}）{content}"
        messages.append({"role": "user", "content": content})
        outcome = _run_loop(session_id, messages, before)
        pending = outcome.pending
        return {
            "content": outcome.content,
            "pending": (
                {
                    "action_id": pending.action_id,
                    "tool": pending.tool,
                    "preview": pending.arguments,
                }
                if pending is not None
                else None
            ),
        }

    @app.post("/api/sessions/{session_id}/confirm")
    def confirm(session_id: str, body: ConfirmBody) -> dict[str, Any]:
        messages = _session_messages(session_id)
        pending = app.state.pending.pop(body.action_id, None)
        if pending is None:
            raise HTTPException(status_code=404, detail="待确认动作不存在或已处理")
        app.state.registry.take_pending(body.action_id)

        arguments = body.record if pending.tool == "append_invoice" else pending.arguments
        try:
            result = app.state.registry.execute_confirmed(pending.tool, arguments)
            result_content = result.content
        except ToolError as exc:
            result_content = str(exc)

        tool_message = {
            "role": "tool",
            "tool_call_id": pending.tool_call_id,
            "content": result_content,
        }
        messages.append(tool_message)
        app.state.sessions.append(session_id, tool_message)
        before = len(messages)
        outcome = _run_loop(session_id, messages, before)
        try:
            written = json.loads(result_content).get("status") == "written"
        except (json.JSONDecodeError, AttributeError):
            written = False
        return {"content": outcome.content or "", "written": written}

    @app.post("/api/sessions/{session_id}/reject")
    def reject(session_id: str, body: RejectBody) -> dict[str, Any]:
        messages = _session_messages(session_id)
        pending = app.state.pending.pop(body.action_id, None)
        if pending is None:
            raise HTTPException(status_code=404, detail="待确认动作不存在或已处理")
        app.state.registry.take_pending(body.action_id)

        tool_message = {
            "role": "tool",
            "tool_call_id": pending.tool_call_id,
            "content": "用户已取消本次写入",
        }
        messages.append(tool_message)
        app.state.sessions.append(session_id, tool_message)
        before = len(messages)
        outcome = _run_loop(session_id, messages, before)
        return {"content": outcome.content or ""}

    @app.post("/api/sessions/{session_id}/handoff")
    def handoff(session_id: str) -> dict[str, str]:
        messages = _session_messages(session_id)
        markdown = build_handoff_markdown(messages, app.state.provider)
        path = app.state.sessions.write_handoff(session_id, markdown)
        return {"markdown": markdown, "path": str(path)}

    if settings.mobile_enabled:
        install_access_middleware(app, mobile)

        @app.get("/m")
        def mobile_page() -> FileResponse:
            return FileResponse(
                resource_path("backend", "static", "m.html"),
                media_type="text/html",
            )

        @app.get("/api/mobile/ping", dependencies=[Depends(require_mobile_token)])
        def mobile_ping() -> dict[str, str]:
            mobile.touch()
            return {"status": "ok", "profile": app.state.settings.active_profile}

        @app.post("/api/mobile/uploads", dependencies=[Depends(require_mobile_token)])
        def mobile_upload(file: UploadFile = File(...)) -> dict[str, str]:
            filename, suffix, content = _read_upload(file)
            item_id = uuid.uuid4().hex
            uploads_dir = app.state.settings.uploads_dir
            uploads_dir.mkdir(parents=True, exist_ok=True)
            (uploads_dir / f"{item_id}{suffix}").write_bytes(content)
            app.state.inbox.create(item_id, filename)
            app.state.inbox_worker.enqueue(item_id)
            return {"item_id": item_id, "status": "uploaded"}

        @app.get("/api/mobile/items/{item_id}", dependencies=[Depends(require_mobile_token)])
        def mobile_item(item_id: str) -> dict[str, Any]:
            try:
                item = app.state.inbox.get(item_id)
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail="收件箱条目不存在") from exc
            return {"id": item.id, "status": item.status, "error": item.error}

        def _mobile_link_payload(ip: str | None) -> dict[str, Any]:
            candidates = get_lan_candidates()
            lan_ip = select_lan_ip(candidates, ip)
            if not lan_ip:
                raise HTTPException(status_code=503, detail="找不到可用的局域网 IPv4 地址，请检查网络连接")
            return {
                "url": mobile.build_url(lan_ip),
                "lan_ip": lan_ip,
                "port": mobile.port,
                "candidates": candidates,
                "last_mobile_seen_at": mobile.last_mobile_seen_at,
            }

        @app.get("/api/mobile/link")
        def mobile_link(ip: str | None = None) -> dict[str, Any]:
            return _mobile_link_payload(ip)

        @app.get("/api/mobile/qr.svg")
        def mobile_qr(ip: str | None = None) -> Response:
            payload = _mobile_link_payload(ip)
            svg = segno.make(payload["url"]).svg_inline()
            return Response(content=svg, media_type="image/svg+xml")

        @app.post("/api/mobile/token/rotate")
        def mobile_rotate_token() -> dict[str, str]:
            mobile.rotate()
            return {"status": "ok"}

    @app.get("/api/inbox")
    def list_inbox() -> dict[str, Any]:
        return {
            "items": [
                item.model_dump(mode="json", exclude={"ocr_text"})
                for item in app.state.inbox.list()
            ]
        }

    @app.get("/api/inbox/{item_id}")
    def get_inbox_item(item_id: str) -> dict[str, Any]:
        try:
            item = app.state.inbox.get(item_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="收件箱条目不存在") from exc
        return item.model_dump(mode="json")

    @app.post("/api/inbox/{item_id}/confirm")
    def confirm_inbox_item(item_id: str, body: InboxConfirmBody) -> dict[str, Any]:
        try:
            item = app.state.inbox.get(item_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="收件箱条目不存在") from exc
        if item.status != "pending_confirmation":
            raise HTTPException(status_code=409, detail=f"条目状态为 {item.status}，不能确认")

        try:
            validated = InvoiceRecord.model_validate(body.record)
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            result = app.state.registry.execute_confirmed(
                "append_invoice", validated.model_dump(mode="json")
            )
            result_content = result.content
        except ToolError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        try:
            data = json.loads(result_content)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=409, detail=result_content) from exc

        if "error" in data:
            raise HTTPException(status_code=409, detail=str(data["error"]))

        status = data.get("status")
        row = data.get("row")
        message = data.get("message", "")
        record_dict = validated.model_dump(mode="json")
        if status == "written":
            app.state.inbox.update(
                item_id,
                status="confirmed",
                record=record_dict,
                written_row=row,
                message=message,
                error=None,
            )
            return {"status": "confirmed", "row": row, "message": message}
        if status == "duplicate":
            app.state.inbox.update(item_id, message=message)
            return {"status": "duplicate", "row": row, "message": message}
        raise HTTPException(status_code=409, detail=message or "写入失败")

    @app.post("/api/inbox/{item_id}/reject")
    def reject_inbox_item(item_id: str) -> dict[str, str]:
        try:
            item = app.state.inbox.get(item_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="收件箱条目不存在") from exc
        if item.status != "pending_confirmation":
            raise HTTPException(status_code=409, detail=f"条目状态为 {item.status}，不能放弃")
        app.state.inbox.update(item_id, status="dismissed", message="用户已放弃", error=None)
        return {"status": "dismissed"}

    @app.post("/api/inbox/{item_id}/retry")
    def retry_inbox_item(item_id: str) -> dict[str, str]:
        try:
            item = app.state.inbox.get(item_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="收件箱条目不存在") from exc
        if item.status != "failed":
            raise HTTPException(status_code=409, detail=f"条目状态为 {item.status}，不能重试")
        app.state.inbox.update(item_id, status="uploaded", error=None, message=None)
        app.state.inbox_worker.enqueue(item_id)
        return {"status": "uploaded"}

    @app.get("/api/images/{image_id}")
    def get_image(image_id: str) -> FileResponse:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", image_id):
            raise HTTPException(status_code=404, detail="图片不存在")
        matches = sorted(app.state.settings.uploads_dir.glob(f"{image_id}.*"))
        if not matches:
            raise HTTPException(status_code=404, detail="图片不存在")
        return FileResponse(matches[0])

    dist_dir = resource_path("frontend", "dist")
    if (dist_dir / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="ui")

    return app


if __name__ == "__main__":
    current_settings = load_settings()
    run_host = current_settings.mobile_host if current_settings.mobile_enabled else "127.0.0.1"
    run_port = current_settings.mobile_port if current_settings.mobile_enabled else 8000
    uvicorn.run(create_app(current_settings), host=run_host, port=run_port)
