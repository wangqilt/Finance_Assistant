from __future__ import annotations

import json
import re
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import segno
import uvicorn
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from backend.agent.loop import AgentLoop
from backend.agent.session import SessionStore
from backend.agent.tools import PendingAction, ToolBatch, ToolError
from backend.config import ConfigError, Settings, load_settings, write_local_overrides
from backend.inbox.store import InboxStore
from backend.inbox.worker import InboxProcessor, InboxWorker
from backend.invoice.ocr import CachedOcrEngine, OcrEngine, RapidOcrEngine
from backend.invoice.schema import InvoiceRecord
from backend.invoice.sheet import LedgerError, find_existing, load_mapping
from backend.invoice.tools import ToolContext, build_registry
from backend.mobile import (
    MobileAccess,
    get_lan_candidates,
    install_access_middleware,
    require_mobile_token,
    select_lan_ip,
)
from backend.paths import ensure_user_layout, get_app_root, resource_path
from backend.providers.openai_compat import OpenAICompatProvider, ProviderError

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


class _LazyOcr:
    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self._engine: OcrEngine | None = None
        self._init_lock = threading.Lock()

    def recognize(self, image_path: Path) -> list[str]:
        with self._init_lock:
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
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="图片文件为空")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="图片大小超过 20MB 限制")
    return filename, suffix, content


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


def _pending_payload(action: PendingAction | None) -> dict[str, Any] | None:
    if action is None:
        return None
    return {"action_id": action.action_id, "tool": action.tool, "preview": action.arguments}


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
    sheet_path = settings.ledger_path

    def duplicate_lookup(record):
        return find_existing(
            sheet_path,
            mapping,
            record.invoice_code,
            record.invoice_number,
            settings.sheet_name,
            settings.header_row,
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
        if not app_instance.state.settings.mobile_enabled:
            yield
            return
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
    dialog_lock = threading.Lock()
    inbox_lock = threading.Lock()
    app.state.inbox = inbox_store
    app.state.inbox_worker = worker
    app.state.mobile = mobile

    @app.exception_handler(ProviderError)
    async def provider_error(request: Request, exc: ProviderError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=502)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "profile": app.state.settings.active_profile}

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return _settings_payload(app.state.settings)

    @app.post("/api/settings/profile")
    def switch_profile(body: ProfileBody) -> dict[str, Any]:
        with dialog_lock:
            current: Settings = app.state.settings
            new_settings = current.model_copy(update={"active_profile": body.profile})
            try:
                new_settings.check_privacy()
                new_provider = _build_provider(new_settings)
                new_registry = build_registry(ToolContext(new_settings, new_provider, ocr, sessions))
                write_local_overrides(current.root, {"active": {"profile": body.profile}})
            except (ConfigError, LedgerError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            processor.provider = new_provider
            app.state.provider = new_provider
            app.state.registry = new_registry
            app.state.settings = new_settings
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
        with dialog_lock:
            messages = _session_messages(session_id)
            saved = sessions.pending(session_id)
            if isinstance(saved, ToolBatch):
                return {"messages": messages, "pending": None, "interrupted": True}
            return {"messages": messages, "pending": _pending_payload(saved), "interrupted": False}

    def _session_messages(session_id: str) -> list[dict[str, Any]]:
        try:
            return app.state.sessions.messages(session_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="会话不存在") from exc

    def _run_loop(
        session_id: str, messages: list[dict[str, Any]], before: int, resume: ToolBatch | None = None
    ) -> dict[str, Any]:
        current: Settings = app.state.settings
        loop = AgentLoop(
            app.state.provider,
            app.state.registry,
            max_turns=current.max_turns,
        )
        try:
            outcome = loop.run(messages, resume=resume)
        except ProviderError as exc:
            if resume is None:
                raise
            # 决定已经落盘；后续模型失败不能让用户重复确认或误以为台账没写。
            sessions.append_turn(session_id, messages[before:])
            return {"content": None, "pending": None, "followup_error": str(exc)}
        sessions.append_turn(session_id, messages[before:], outcome.pending)
        if outcome.pending is not None:
            loop.registry.take_pending(outcome.pending.action_id)
        return {"content": outcome.content, "pending": _pending_payload(outcome.pending)}

    @app.post("/api/sessions/{session_id}/chat")
    def chat(session_id: str, body: ChatBody) -> dict[str, Any]:
        with dialog_lock:
            messages = _session_messages(session_id)
            if sessions.pending(session_id) is not None:
                raise HTTPException(status_code=409, detail="请先处理当前未完成的工具调用")
            before = len(messages)
            content = body.text
            if body.image_id:
                content = f"（图片 image_id={body.image_id}）{content}"
            messages.append({"role": "user", "content": content})
            return _run_loop(session_id, messages, before)

    @app.post("/api/sessions/{session_id}/resume")
    def resume_session(session_id: str) -> dict[str, Any]:
        with dialog_lock:
            messages = _session_messages(session_id)
            batch = sessions.pending(session_id)
            if not isinstance(batch, ToolBatch):
                raise HTTPException(status_code=409, detail="本会话没有中断的工具队列")
            return _run_loop(session_id, messages, len(messages), resume=batch)

    def _write_invoice(record: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        try:
            validated = InvoiceRecord.model_validate(record).model_dump(mode="json")
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            result = app.state.registry.execute_confirmed("append_invoice", validated)
            data = json.loads(result.content)
        except ToolError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=409, detail="台账工具未返回有效的写入结果") from exc
        if data.get("status") not in ("written", "duplicate"):
            raise HTTPException(status_code=409, detail=data.get("error") or "写入失败")
        return data, validated

    def _resolve(session_id: str, action_id: str, record: dict[str, Any] | None) -> dict[str, Any]:
        messages = _session_messages(session_id)
        pending = sessions.pending(session_id)
        if not isinstance(pending, PendingAction) or pending.action_id != action_id or pending.tool != "append_invoice":
            raise HTTPException(status_code=404, detail="待确认动作不存在或已处理")

        if record is None:
            written = False
            message = result_content = "用户已取消本次写入"
        else:
            data, _ = _write_invoice(record)
            written = data["status"] == "written"
            message = data["message"]
            result_content = json.dumps(data, ensure_ascii=False)

        tool_message = {
            "role": "tool",
            "tool_call_id": pending.tool_call_id,
            "content": result_content,
        }
        messages.append(tool_message)
        # 已决定的动作不能重放。即使下一次读工具中断，也要能找回未处理的队列。
        batch = pending.continuation
        sessions.append_turn(session_id, [tool_message], batch if batch.remaining_calls else None)
        response = _run_loop(session_id, messages, len(messages), resume=batch)
        return {**response, "written": written, "message": message}

    @app.post("/api/sessions/{session_id}/confirm")
    def confirm(session_id: str, body: ConfirmBody) -> dict[str, Any]:
        with dialog_lock:
            return _resolve(session_id, body.action_id, body.record)

    @app.post("/api/sessions/{session_id}/reject")
    def reject(session_id: str, body: RejectBody) -> dict[str, Any]:
        with dialog_lock:
            return _resolve(session_id, body.action_id, None)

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

    def _require_inbox_status(item_id: str, expected: str) -> None:
        try:
            item = inbox_store.get(item_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="收件箱条目不存在") from exc
        if item.status != expected:
            raise HTTPException(status_code=409, detail=f"条目状态为 {item.status}，不能执行本次操作")

    @app.post("/api/inbox/{item_id}/confirm")
    def confirm_inbox_item(item_id: str, body: InboxConfirmBody) -> dict[str, Any]:
        # 状态检查与更新要覆盖同一次决定，不能只依靠台账锁防止不同编辑值重复入账。
        with inbox_lock:
            _require_inbox_status(item_id, "pending_confirmation")
            data, record_dict = _write_invoice(body.record)
            if data["status"] == "duplicate":
                inbox_store.update(item_id, message=data["message"])
                return data
            inbox_store.update(
                item_id, status="confirmed", record=record_dict, written_row=data["row"],
                message=data["message"], error=None,
            )
            return {**data, "status": "confirmed"}

    @app.post("/api/inbox/{item_id}/reject")
    def reject_inbox_item(item_id: str) -> dict[str, str]:
        with inbox_lock:
            _require_inbox_status(item_id, "pending_confirmation")
            inbox_store.update(item_id, status="dismissed", message="用户已放弃", error=None)
        return {"status": "dismissed"}

    @app.post("/api/inbox/{item_id}/retry")
    def retry_inbox_item(item_id: str) -> dict[str, str]:
        with inbox_lock:
            _require_inbox_status(item_id, "failed")
            inbox_store.update(item_id, status="uploaded", error=None, message=None)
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
    application = create_app()
    current_settings = application.state.settings
    run_host = current_settings.mobile_host if current_settings.mobile_enabled else "127.0.0.1"
    uvicorn.run(application, host=run_host, port=current_settings.mobile_port)
