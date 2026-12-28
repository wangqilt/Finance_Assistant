# 手机拍照上传 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在已完成的财务小助手本地应用上增加「同一可控局域网内手机扫码拍照/选图 → 自动上传 → 电脑自动识别 → 独立手机收件箱 → 桌面人工确认写入台账」的完整链路。

**Architecture:** FastAPI 绑定局域网地址并安装访问中间件（局域网只能访问 `/m` 与 `/api/mobile/*`，桌面接口仅环回）；手机端是 FastAPI 托管的独立原生 HTML+JS 页面，token 放在 URL fragment 并用请求头传递；上传后落盘到 `uploads/`、创建 `InboxStore` 条目并由单消费者 `InboxWorker` 复用现有 OCR/抽取/查重链路处理；桌面 Vue 端新增 `MobileUploadPanel` 轮询收件箱，确认写入复用现有 `append_invoice` 工具链路与 `ledger_lock`。

**Tech Stack:** Python 3.11+、FastAPI、pydantic v2、requests、openpyxl、RapidOCR (onnxruntime)、pytest、segno（二维码 SVG）；Vue 3 + Vite（纯 JS）；手机端原生 HTML+JS（无构建依赖）。

**Spec:** `docs/superpowers/specs/2026-12-28-mobile-upload-design.md`；基础设计 `docs/superpowers/specs/2026-12-24-invoice-agent-design.md`；基础计划 `docs/superpowers/plans/2026-12-24-invoice-agent.md`

**前置条件：** 基础计划 Task 1–16 已完成（应用可运行、现有测试全绿）。本计划依赖的既有接口以基础计划 Interfaces 为准。

## Global Constraints

- 适用场景：手机与运行应用的电脑在同一可控局域网；电脑应用运行中才可上传；v1 不做跨网络、隧道、邮箱/IM、原生 App、手机端确认。
- `[mobile]` 默认 `enabled = false`；启用时 `host = "0.0.0.0"`、`port = 8000`；`[storage].inbox_dir` 默认 `data/inbox`。
- 局域网来源只能访问 `GET /m` 与 `/api/mobile/*`；其余路径 `403`；桌面收件箱/图片/会话/设置接口仅环回可访问。
- Host 头只接受 `localhost`、环回 IP 或私有 IPv4 字面量；非法 Host `403`（防 DNS 重绑定）。
- 环回来源的写接口（POST/PUT/DELETE）要求 `X-Requested-With: finance-assistant`，`Origin` 存在时须匹配本机源；前端 `api.js` 统一带头。
- 手机 token 用 `secrets.token_urlsafe(24)`，启动生成、可手动刷新、不落盘；只放在 URL fragment（`/m#token=...`），客户端用 `X-Mobile-Token` 头发送。
- 上传限制：后缀 `{.jpg,.jpeg,.png,.bmp,.webp,.tif,.tiff}`，大小上限 20MB；遇到 HEIC 等不支持格式给出明确提示。
- 收件箱状态：`uploaded → processing → pending_confirmation → confirmed | dismissed`，`processing → failed → uploaded`（重试）；启动时把遗留 `processing` 重置为 `uploaded` 并重新入队。
- 识别判定：`extract_invoice` 返回 error 或 13 个字段全为空 → `failed`（「未识别到发票字段」或具体错误）；任一字段非空 → `pending_confirmation`；确认仍由服务端查重、审计、备份、`invoice_number` 非空约束兜底。
- 并发安全：`provider.chat` 线程安全；`CachedOcrEngine` 加锁；所有台账写入路径共用 `ledger_lock` 包裹「查重 → 审计 → 备份 → 追加 → 保存」。
- 原图路径 `data/uploads/<item_id><suffix>`，收件箱条目 `data/inbox/<item_id>/item.json`；`data/` 不进 git。
- 图片只在局域网传输与本地 OCR；云端模型仍只接收 OCR 文本；不引入 MCP。

## Review Focus

1. **局域网与浏览器边界**：局域网来源访问桌面接口返回 403、手机路由无 token 返回 401、非法 Host/跨源 Origin/缺少 CSRF 头被拒，且不泄露会话/设置/台账路径。测试落到 Task 3（中间件）、Task 5（手机路由）、Task 6（收件箱与图片路由）。
2. **非发票/全空抽取**：扫描件、截图导致抽取报错或 13 字段全空时状态为 `failed`，不产生待确认卡片、不写台账；有部分字段但缺发票号时进入待确认，确认时必须被拒直到补全。测试落到 Task 4、Task 6。
3. **重复与审计拦截**：同一发票重复上传在收件箱提示已存在，确认时服务端拒绝且不新增行；台账含图表/宏/透视表时确认被拒、原文件不动、条目保留待确认。测试落到 Task 6。
4. **崩溃与并发**：处理中崩溃重启后条目重置并重新入队；桌面确认与手机 worker 同时写台账时备份不互相覆盖、行不丢。测试落到 Task 1（reset_stale）、Task 2（锁）、Task 4（enqueue_pending）。
5. **token 与手机端失败路径**：刷新 token 后旧链接失效；手机页面无 token/网络失败/上传非法格式有可读提示；应用关闭时手机明确提示连不上。测试落到 Task 3、Task 5、Task 7/8。

---

### Task 1: 配置扩展与收件箱存储

**Files:**
- Modify: `backend/config.py`
- Create: `backend/inbox/__init__.py`, `backend/inbox/models.py`, `backend/inbox/store.py`
- Test: `tests/test_config_mobile.py`, `tests/test_inbox_store.py`

**Interfaces:**
- Consumes: 基础计划 Task 1 `Settings`、`load_settings(root)`。
- Produces:
  - `Settings` 增加 `mobile_enabled: bool`、`mobile_host: str`、`mobile_port: int`、`inbox_dir: Path`
  - `class InboxStatus`（`Literal["uploaded", "processing", "pending_confirmation", "failed", "confirmed", "dismissed"]`）
  - `class InboxItem(BaseModel)`：`id: str`、`created_at: str`、`updated_at: str`、`status: InboxStatus`、`image_id: str`、`original_filename: str`、`record: dict | None = None`、`ocr_text: str | None = None`、`error: str | None = None`、`duplicate: dict | None = None`、`written_row: int | None = None`、`message: str | None = None`
  - `class InboxStore`: `__init__(self, root: Path)`；`create(self, image_id: str, original_filename: str) -> InboxItem`；`get(self, item_id: str) -> InboxItem`；`list(self) -> list[InboxItem]`；`update(self, item_id: str, **fields) -> InboxItem`；`reset_stale(self) -> int`

- [ ] **Step 1: 写失败测试**

`tests/test_config_mobile.py`：

```python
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
```

`tests/test_inbox_store.py`：

```python
def test_create_item_writes_item_json_and_defaults(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    item = store.create("abc123", "IMG_1.jpg")
    assert item.id == "abc123" and item.image_id == "abc123"
    assert item.status == "uploaded"
    assert (tmp_path / "inbox" / "abc123" / "item.json").exists()
    assert store.get("abc123") == item

def test_update_persists_fields_and_timestamp(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    store.create("a", "a.jpg")
    updated = store.update("a", status="pending_confirmation", record={"invoice_number": "1"}, message=None)
    assert updated.status == "pending_confirmation"
    assert store.get("a").record == {"invoice_number": "1"}

def test_list_sorted_newest_first(tmp_path, monkeypatch):
    times = iter(["2026-12-28T10:00:00+08:00", "2026-12-28T10:01:00+08:00"])
    monkeypatch.setattr("backend.inbox.store._now", lambda: next(times))
    store = InboxStore(tmp_path / "inbox")
    store.create("old", "old.jpg")
    store.create("new", "new.jpg")
    assert [i.id for i in store.list()] == ["new", "old"]

def test_reset_stale_requeues_processing_only(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    store.create("a", "a.jpg"); store.update("a", status="processing")
    store.create("b", "b.jpg"); store.update("b", status="confirmed")
    assert store.reset_stale() == 1
    assert store.get("a").status == "uploaded"
    assert store.get("b").status == "confirmed"

def test_unknown_item_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        InboxStore(tmp_path).get("nope")
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_config_mobile.py tests/test_inbox_store.py -v`
Expected: FAIL（`Settings` 无 mobile 字段 / `backend.inbox` 不存在）

- [ ] **Step 3: 实现**

`backend/config.py`：在 `Settings` 增加上述四个字段；`load_settings` 读取 `[mobile]`（缺失时 `enabled=False`、`host="127.0.0.1"`、`port=8000`），`enabled` 为真但未写 host 时仍默认 `"0.0.0.0"`（可用 `mobile.get("host", "0.0.0.0" if enabled else "127.0.0.1")`）；`storage.inbox_dir` 解析为相对 `root` 的 `Path`，默认 `root / "data/inbox"`。分层合并逻辑复用基础 Task 1 的递归合并。

`backend/inbox/models.py`：定义 `InboxStatus` 与 `InboxItem`，`ConfigDict(extra="forbid")`。

`backend/inbox/store.py`：`_now() -> str` 返回 `datetime.now().astimezone().isoformat(timespec="seconds")`；`create` 用 `item_id=image_id`，构造目录 `root/<item_id>/item.json`；写入用同目录临时文件 `item.json.tmp` + `os.replace`，JSON 用 `ensure_ascii=False, indent=2`；`get` 不存在抛 `FileNotFoundError`；`list` 读取 `*/item.json` 并按 `created_at` 倒序；`update` 合并字段、刷新 `updated_at`、写回；`reset_stale` 对所有 `status == "processing"` 改为 `uploaded` 并返回数量。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_config_mobile.py tests/test_inbox_store.py -v`
Expected: PASS（8 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/config.py backend/inbox tests/test_config_mobile.py tests/test_inbox_store.py
git commit -m "feat: 手机上传配置与收件箱模型/存储"
```

---

### Task 2: 并发安全加固

**Files:**
- Modify: `backend/providers/openai_compat.py`, `backend/invoice/ocr.py`, `backend/invoice/sheet.py`
- Test: `tests/test_concurrency.py`

**Interfaces:**
- Consumes: 基础 Task 2 `OpenAICompatProvider.chat`、Task 7 `CachedOcrEngine`、Task 9 `append_record`。
- Produces: 线程安全的 `OpenAICompatProvider._lock`、`CachedOcrEngine._lock`、`backend.invoice.sheet._LEDGER_LOCK`；`append_record` 通过 `_append_record_locked(...)` 执行主体（签名与 `append_record` 相同）。

- [ ] **Step 1: 写失败测试**

`tests/test_concurrency.py`：

```python
class _SlowHttp:
    def __init__(self):
        self.active = 0; self.max_active = 0; self.lock = threading.Lock()
    def post(self, url, json=None, headers=None, timeout=None):
        with self.lock:
            self.active += 1; self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        with self.lock:
            self.active -= 1
        return _Resp({"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})

class _SlowEngine:
    def __init__(self):
        self.calls = 0; self.active = 0; self.max_active = 0; self.lock = threading.Lock()
    def recognize(self, image_path):
        with self.lock:
            self.calls += 1; self.active += 1; self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        with self.lock:
            self.active -= 1
        return ["发票号码 123"]

def test_provider_serializes_http_calls():
    http = _SlowHttp()
    p = OpenAICompatProvider("http://h/v1", "", "m", http=http)
    threads = [threading.Thread(target=lambda: p.chat([{"role": "user", "content": "hi"}])) for _ in range(2)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert http.max_active == 1

def test_cached_ocr_serializes_same_image(tmp_path):
    engine = _SlowEngine()
    cached = CachedOcrEngine(engine, tmp_path / "cache")
    img = tmp_path / "inv.jpg"; img.write_bytes(b"x")
    threads = [threading.Thread(target=lambda: cached.recognize(img)) for _ in range(2)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert engine.calls == 1 and engine.max_active == 1

def test_append_record_holds_ledger_lock(tmp_path, monkeypatch):
    active = 0; max_active = 0; lock = threading.Lock()
    def fake_locked(*args, **kwargs):
        nonlocal active, max_active
        with lock:
            active += 1; max_active = max(max_active, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return AppendResult("written", 2, "ok")
    monkeypatch.setattr("backend.invoice.sheet._append_record_locked", fake_locked)
    threads = [threading.Thread(target=lambda: append_record(Path("x.xlsx"), {}, InvoiceRecord(), Path("bk"))) for _ in range(2)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert max_active == 1
```

`_Resp` 用 `status_code = 200`、`text` 返回 JSON 字符串、`json()` 返回 payload 的小替身（与基础 Task 2 的 DummyHttp 响应等价）。

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_concurrency.py -v`
Expected: FAIL（`max_active` 大于 1 / `_append_record_locked` 不存在）

- [ ] **Step 3: 实现**

- `OpenAICompatProvider.__init__` 增加 `self._lock = threading.Lock()`；`chat` 中只把 `self.http.post(...)` 一行包在 `with self._lock:`（不包含响应解析）。
- `CachedOcrEngine.__init__` 增加 `self._lock = threading.Lock()`；`recognize` 在锁内完成「查缓存 → 调 engine → 写缓存」整段。
- `backend/invoice/sheet.py`：模块级 `_LEDGER_LOCK = threading.Lock()`；把现有 `append_record` 的主体原样改名为 `_append_record_locked`；新 `append_record` 只做 `with _LEDGER_LOCK: return _append_record_locked(...)`。函数签名与返回值保持不变。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_concurrency.py -v`
Expected: PASS（3 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/providers/openai_compat.py backend/invoice/ocr.py backend/invoice/sheet.py tests/test_concurrency.py
git commit -m "fix: 加固 provider/OCR/台账写入的并发安全"
```

---

### Task 3: 手机访问控制（token、局域网地址、中间件）

**Files:**
- Create: `backend/mobile.py`
- Test: `tests/test_mobile_access.py`

**Interfaces:**
- Produces:
  - `MOBILE_TOKEN_HEADER = "X-Mobile-Token"`、`CSRF_HEADER = "X-Requested-With"`、`CSRF_VALUE = "finance-assistant"`
  - `class MobileAccess`: `__init__(self, port: int = 8000)`；属性 `token: str`、`port: int`、`last_mobile_seen_at: str | None`；`rotate(self) -> str`；`verify(self, token: str | None) -> bool`；`touch(self) -> None`；`build_url(self, host: str) -> str`（返回 `http://{host}:{port}/m#token={token}`）
  - `def normalize_client_host(host: str) -> str`；`def is_loopback_host(host: str) -> bool`
  - `def host_header_allowed(host_header: str) -> bool`
  - `def lan_path_allowed(path: str) -> bool`
  - `def get_lan_candidates() -> list[str]`；`def select_lan_ip(candidates: list[str], requested: str | None = None) -> str | None`
  - `def install_access_middleware(app: FastAPI, access: MobileAccess) -> None`
  - `def require_mobile_token(request: Request) -> None`

- [ ] **Step 1: 写失败测试**

`tests/test_mobile_access.py`：

```python
def _client(app, host="127.0.0.1", headers=None):
    return TestClient(app, base_url=f"http://{host}:8000", client=(host, 50000), headers=headers or {})

def _mini_app(access):
    app = FastAPI()
    app.state.mobile = access
    @app.get("/api/health")
    def health(): return {"status": "ok"}
    @app.get("/m")
    def mobile_page(): return PlainTextResponse("mobile")
    @app.get("/api/mobile/ping", dependencies=[Depends(require_mobile_token)])
    def ping(request: Request):
        request.app.state.mobile.touch()
        return {"status": "ok"}
    @app.post("/api/action")
    def action(): return {"ok": True}
    install_access_middleware(app, access)
    return app

def test_token_rotate_and_fragment_url():
    access = MobileAccess(port=8123)
    old = access.token
    assert access.build_url("10.0.0.5").startswith("http://10.0.0.5:8123/m#token=")
    assert "?token=" not in access.build_url("10.0.0.5")
    access.rotate()
    assert access.verify(old) is False and access.verify(access.token) is True

def test_host_header_and_lan_path_rules():
    assert host_header_allowed("127.0.0.1:8000") and host_header_allowed("localhost:8000")
    assert host_header_allowed("10.109.168.103:8000")
    assert not host_header_allowed("evil.example") and not host_header_allowed("8.8.8.8:8000")
    assert lan_path_allowed("/m") and lan_path_allowed("/api/mobile/uploads")
    assert not lan_path_allowed("/api/inbox") and not lan_path_allowed("/api/sessions")

def test_lan_client_blocked_from_desktop_routes_but_can_open_mobile_page():
    access = MobileAccess()
    app = _mini_app(access)
    lan = _client(app, host="10.0.0.50")
    assert lan.get("/api/health").status_code == 403
    assert lan.get("/m").status_code == 200
    assert lan.get("/api/mobile/ping").status_code == 401

def test_mobile_ping_requires_token_and_touches_last_seen():
    access = MobileAccess()
    app = _mini_app(access)
    lan = _client(app, host="10.0.0.50")
    assert lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: "bad"}).status_code == 401
    r = lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: access.token})
    assert r.status_code == 200 and access.last_mobile_seen_at is not None

def test_loopback_write_requires_csrf_header_and_same_origin():
    access = MobileAccess()
    app = _mini_app(access)
    local = _client(app)
    assert local.post("/api/action").status_code == 403
    assert local.post("/api/action", headers={CSRF_HEADER: CSRF_VALUE}).status_code == 200
    bad = local.post("/api/action", headers={CSRF_HEADER: CSRF_VALUE, "Origin": "http://evil.example"})
    assert bad.status_code == 403

def test_domain_host_header_rejected():
    access = MobileAccess()
    app = _mini_app(access)
    local = _client(app)
    assert local.get("/api/health", headers={"Host": "evil.example"}).status_code == 403
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_mobile_access.py -v`
Expected: FAIL（`backend.mobile` 不存在）

- [ ] **Step 3: 实现 `backend/mobile.py`**

- token：`secrets.token_urlsafe(24)`；`verify` 用 `secrets.compare_digest(token or "", self.token)`；`rotate` 重新生成并返回；`touch` 把 `datetime.now().astimezone().isoformat(timespec="seconds")` 写入 `last_mobile_seen_at`。
- Host 校验：解析 `host_header` 去掉端口；`localhost`（大小写不敏感）或 `ipaddress.ip_address` 为 IPv4 且 `is_private` 或 `is_loopback` 才通过；域名/公网 IPv4 拒绝。
- 中间件：
  - 先校验 Host，不通过返回 `JSONResponse({"detail": "非法 Host"}, status_code=403)`。
  - `normalize_client_host` 去掉 `::ffff:` 前缀；`is_loopback_host` 为 `127.0.0.1`/`::1`。
  - 环回：若方法为 `POST/PUT/PATCH/DELETE`，要求 `X-Requested-With == finance-assistant`；若带 `Origin`，其 host 必须是 `localhost` 或 `127.0.0.1`。失败返回 403。
  - 非环回：仅当 `lan_path_allowed(path)` 为真时放行；否则 403。`/api/mobile/*` 的 token 由路由依赖校验。
- `require_mobile_token(request)`：从 `request.app.state.mobile` 读取并校验 `request.headers.get(MOBILE_TOKEN_HEADER)`，失败抛 `HTTPException(401, "二维码已失效，请在电脑上刷新后重新扫码")`。
- `get_lan_candidates()`：用 UDP socket 连接 `8.8.8.8:80` 取默认出站 IPv4（不实际发包）+ `socket.gethostbyname_ex(socket.gethostname())` 的 IPv4，过滤环回/169.254，去重且默认地址排第一；异常时返回 `[]`。`select_lan_ip`：`requested` 在候选内则用它，否则取候选第一个，空返回 `None`。
- `install_access_middleware` 用 `@app.middleware("http")` 注册；必须早于 `TestClient` 首次请求调用。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_mobile_access.py -v`
Expected: PASS（6 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/mobile.py tests/test_mobile_access.py
git commit -m "feat: 手机 token、局域网地址与访问控制中间件"
```

---

### Task 4: 收件箱处理管线与后台 worker

**Files:**
- Create: `backend/inbox/worker.py`
- Test: `tests/test_inbox_worker.py`

**Interfaces:**
- Consumes: Task 1 `InboxStore` / `InboxItem`；基础 Task 6–9 `InvoiceRecord`、`extract_invoice`、`ExtractionResult`、`LedgerError`、`OcrEngine`；测试替身 `ScriptedProvider`、`FakeEngine`。
- Produces:
  - `@dataclass class InboxProcessResult`：`status: Literal["pending_confirmation", "failed"]`、`record: dict | None = None`、`ocr_text: str | None = None`、`error: str | None = None`、`duplicate: dict | None = None`
  - `class InboxProcessor`: `__init__(self, provider: Any, ocr: Any, duplicate_lookup: Callable[[InvoiceRecord], dict | None])`；`__call__(self, item: InboxItem, image_path: Path) -> InboxProcessResult`
  - `class InboxWorker`: `__init__(self, store: InboxStore, uploads_dir: Path, processor: Callable[[InboxItem, Path], InboxProcessResult])`；`start(self) -> None`、`stop(self) -> None`、`enqueue(self, item_id: str) -> None`、`enqueue_pending(self) -> int`、`process_once(self) -> bool`

- [ ] **Step 1: 写失败测试**

`tests/test_inbox_worker.py`：

```python
def _item(tmp_path):
    return InboxStore(tmp_path / "inbox").create("i1", "a.jpg")

def test_processor_valid_invoice_returns_pending_and_duplicate(tmp_path):
    p = ScriptedProvider([ChatReply('{"invoice_number": "123", "total": "113"}', [], {})])
    proc = InboxProcessor(p, FakeEngine(["发票号码 123"]), duplicate_lookup=lambda r: {"发票号码": "123"})
    res = proc(_item(tmp_path), Path("a.jpg"))
    assert res.status == "pending_confirmation"
    assert res.record["invoice_number"] == "123"
    assert res.duplicate == {"发票号码": "123"}

def test_processor_all_null_record_fails(tmp_path):
    p = ScriptedProvider([ChatReply("{}", [], {})])
    res = InboxProcessor(p, FakeEngine(["随便"]), duplicate_lookup=lambda r: None)(_item(tmp_path), Path("a.jpg"))
    assert res.status == "failed" and "未识别到发票字段" in res.error

def test_processor_extraction_error_fails(tmp_path):
    p = ScriptedProvider([ChatReply("不是 JSON", [], {}), ChatReply("还是不是", [], {})])
    res = InboxProcessor(p, FakeEngine(["文字"]), duplicate_lookup=lambda r: None)(_item(tmp_path), Path("a.jpg"))
    assert res.status == "failed" and "抽取失败" in res.error

def test_worker_processes_item_and_updates_status(tmp_path):
    store = InboxStore(tmp_path / "inbox"); store.create("i1", "a.jpg")
    uploads = tmp_path / "uploads"; uploads.mkdir(); (uploads / "i1.jpg").write_bytes(b"x")
    proc = lambda item, path: InboxProcessResult(status="pending_confirmation", record={"invoice_number": "1"})
    worker = InboxWorker(store, uploads, proc)
    worker.enqueue("i1")
    assert worker.process_once() is True
    item = store.get("i1")
    assert item.status == "pending_confirmation" and item.record == {"invoice_number": "1"}

def test_worker_missing_image_marks_failed(tmp_path):
    store = InboxStore(tmp_path / "inbox"); store.create("i1", "a.jpg")
    worker = InboxWorker(store, tmp_path / "uploads", lambda i, p: InboxProcessResult("failed", error="x"))
    worker.enqueue("i1")
    assert worker.process_once() is True
    assert store.get("i1").status == "failed" and "图片" in store.get("i1").error

def test_enqueue_pending_only_enqueues_uploaded(tmp_path):
    store = InboxStore(tmp_path / "inbox")
    store.create("a", "a.jpg")
    store.create("b", "b.jpg"); store.update("b", status="confirmed")
    worker = InboxWorker(store, tmp_path, lambda i, p: InboxProcessResult("failed", error="x"))
    assert worker.enqueue_pending() == 1
    assert worker.process_once() is True
    assert worker.process_once() is False
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_inbox_worker.py -v`
Expected: FAIL（`backend.inbox.worker` 不存在）

- [ ] **Step 3: 实现 `backend/inbox/worker.py`**

- `InboxProcessor.__call__`：`ocr_text = "\n".join(self.ocr.recognize(image_path))`；`res = extract_invoice(ocr_text, self.provider)`；`res.error` → `InboxProcessResult("failed", error=res.error, ocr_text=ocr_text)`；`all(v is None for v in res.record.model_dump().values())` → `failed`，`error="未识别到发票字段"`；否则调用 `duplicate_lookup(res.record)`（捕获 `LedgerError` 时返回 `None`），返回 `pending_confirmation`，`record=res.record.model_dump(mode="json")`、`ocr_text`、`duplicate`。
- `InboxWorker`：`queue.Queue[str]`、`threading.Thread(daemon=True)`、`threading.Event`。`enqueue` 放入队列；`enqueue_pending` 把所有 `status=="uploaded"` 的条目入队并返回数量；`process_once` 用 `get_nowait()`，空返回 `False`，否则处理该条目返回 `True`。`_process_item`：`update(status="processing", error=None)`；在 `uploads_dir` 用 `f"{item_id}.*"` 找图，找不到则 `update(status="failed", error="图片不存在")` 并返回；调用 processor；成功写 `status`/`record`/`ocr_text`/`error`/`duplicate`；processor 抛异常时写 `failed` 与 `f"处理失败: {exc}"`。后台循环 `while not stop_event: try get(timeout=0.1) ...`；`stop()` 设事件并置未完成队列 sentinel（`enqueue` 一个 `_STOP` 或 join 线程）。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_inbox_worker.py -v`
Expected: PASS（6 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/inbox/worker.py tests/test_inbox_worker.py
git commit -m "feat: 收件箱抽取管线与后台 worker"
```

---

### Task 5: 手机 HTTP 入口与手机页面

**Files:**
- Modify: `backend/main.py`, `requirements.txt`, `config/config.toml`（基础 Task 1 的文件）
- Create: `backend/static/m.html`
- Test: `tests/test_mobile_api.py`

**Interfaces:**
- Consumes: Task 1 `Settings`/`InboxStore`、Task 3 `MobileAccess`/中间件/依赖、Task 4 `InboxWorker`；基础 Task 12 `create_app(settings=None, provider=None)`。
- Produces:
  - `create_app(settings: Settings | None = None, provider: Any | None = None, inbox_worker: Any | None = None) -> FastAPI`
  - `app.state.mobile`、`app.state.inbox`、`app.state.inbox_worker`
  - 路由：`GET /m`、`GET /api/mobile/ping`、`POST /api/mobile/uploads`、`GET /api/mobile/items/{item_id}`、`GET /api/mobile/link`、`GET /api/mobile/qr.svg`、`POST /api/mobile/token/rotate`
  - 启动入口按 `settings.mobile_enabled` 选择绑定 `127.0.0.1` 或 `settings.mobile_host:settings.mobile_port`

- [ ] **Step 1: 写失败测试**

`tests/test_mobile_api.py` 的 fixture helper：用临时根写最小配置（deepseek/ollama、`sheet.path`、`storage.*`、`[mobile] enabled = true host = "0.0.0.0" port = 8000`）、`config/column_mapping.yaml` 与一个空台账；`load_settings(tmp_path)` 得到 `settings`。定义 `FakeWorker`（记录 `started`、`enqueued`、`enqueue_pending` 返回 0、`start/stop` 无操作）与客户端 helper：

```python
def _lan_client(app, host="10.0.0.50"):
    return TestClient(app, base_url=f"http://{host}:8000", client=(host, 50000))
def _local_client(app):
    return TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000),
                      headers={CSRF_HEADER: CSRF_VALUE})
```

测试：

```python
def test_mobile_page_served_over_lan(tmp_path):
    app, _ = _app(tmp_path)
    r = _lan_client(app).get("/m")
    assert r.status_code == 200
    assert "X-Mobile-Token" in r.text and 'capture="environment"' in r.text

def test_ping_requires_token_and_updates_last_seen(tmp_path):
    app, _ = _app(tmp_path)
    lan = _lan_client(app)
    assert lan.get("/api/mobile/ping").status_code == 401
    r = lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: app.state.mobile.token})
    assert r.json()["status"] == "ok" and app.state.mobile.last_mobile_seen_at

def test_upload_creates_item_saves_file_and_enqueues(tmp_path):
    app, worker = _app(tmp_path)
    lan = _lan_client(app)
    r = lan.post("/api/mobile/uploads",
                 headers={MOBILE_TOKEN_HEADER: app.state.mobile.token},
                 files={"file": ("发票.jpg", b"fake-bytes", "image/jpeg")})
    data = r.json()
    assert r.status_code == 200 and data["status"] == "uploaded"
    item_id = data["item_id"]
    assert (tmp_path / "data/uploads" / f"{item_id}.jpg").exists()
    assert app.state.inbox.get(item_id).original_filename == "发票.jpg"
    assert worker.enqueued == [item_id]
    status = lan.get(f"/api/mobile/items/{item_id}", headers={MOBILE_TOKEN_HEADER: app.state.mobile.token}).json()
    assert status == {"id": item_id, "status": "uploaded", "error": None}

def test_upload_rejects_bad_suffix_and_oversize(tmp_path, monkeypatch):
    app, _ = _app(tmp_path)
    lan = _lan_client(app); headers = {MOBILE_TOKEN_HEADER: app.state.mobile.token}
    bad = lan.post("/api/mobile/uploads", headers=headers,
                   files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert bad.status_code == 400
    monkeypatch.setattr("backend.main.MAX_UPLOAD_BYTES", 3)
    big = lan.post("/api/mobile/uploads", headers=headers,
                   files={"file": ("big.jpg", b"12345", "image/jpeg")})
    assert big.status_code == 413

def test_link_uses_fragment_token_and_candidates(tmp_path, monkeypatch):
    app, _ = _app(tmp_path)
    monkeypatch.setattr("backend.main.get_lan_candidates", lambda: ["10.0.0.5", "192.168.1.5"])
    local = _local_client(app)
    data = local.get("/api/mobile/link", params={"ip": "192.168.1.5"}).json()
    assert data["lan_ip"] == "192.168.1.5" and data["candidates"] == ["10.0.0.5", "192.168.1.5"]
    assert data["url"].startswith("http://192.168.1.5:8000/m#token=")
    assert "?token=" not in data["url"]

def test_qr_svg(tmp_path, monkeypatch):
    app, _ = _app(tmp_path)
    monkeypatch.setattr("backend.main.get_lan_candidates", lambda: ["10.0.0.5"])
    r = _local_client(app).get("/api/mobile/qr.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in r.text

def test_rotate_invalidates_old_token(tmp_path):
    app, _ = _app(tmp_path)
    old = app.state.mobile.token
    local = _local_client(app)
    assert local.post("/api/mobile/token/rotate").status_code == 200
    lan = _lan_client(app)
    assert lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: old}).status_code == 401
    assert lan.get("/api/mobile/ping", headers={MOBILE_TOKEN_HEADER: app.state.mobile.token}).status_code == 200

def test_mobile_routes_absent_when_disabled(tmp_path):
    app, _ = _app(tmp_path, mobile_enabled=False)
    assert TestClient(app).get("/m").status_code == 404
```

`_app(tmp_path, mobile_enabled=True)` 返回 `(create_app(settings=..., provider=ScriptedProvider([]), inbox_worker=FakeWorker()), worker)`。

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_mobile_api.py -v`
Expected: FAIL（路由 404 / 无 `app.state.mobile`）

- [ ] **Step 3: 实现**

- `requirements.txt` 增加 `segno`。
- `config/config.toml` 增加 `[mobile] enabled = true / host = "0.0.0.0" / port = 8000` 与 `[storage] inbox_dir = "data/inbox"`（基础 Task 1 产物；测试用的最小配置可自行覆盖）。
- `backend/main.py`：
  - 模块常量 `MAX_UPLOAD_BYTES = 20 * 1024 * 1024` 与后缀白名单；抽出 `_read_upload(file) -> bytes` 校验大小/后缀（桌面上传与手机上传共用；超出抛 413、非法后缀 400）。
  - `create_app(settings=None, provider=None, inbox_worker=None)`：`settings = settings or load_settings()`；已有构造逻辑保留；`app.state.mobile = MobileAccess(settings.mobile_port)`；`app.state.inbox = InboxStore(settings.inbox_dir)`；复用 `create_app` 内已有 `ToolContext` 的 OCR 构造 `InboxProcessor(provider, ctx.ocr, duplicate_lookup)`（`duplicate_lookup` 用 `load_mapping` + `find_existing(settings.sheet_path, mapping, r.invoice_code, r.invoice_number, settings.sheet_name)`；`LedgerError` 在 processor 内吞掉）；`inbox_worker` 参数可注入测试替身。lifespan：启动时 `reset_stale()`、`worker.enqueue_pending()`、`worker.start()`；关闭时 `worker.stop()`。
  - 仅当 `settings.mobile_enabled` 时：`install_access_middleware(app, app.state.mobile)` 并注册手机路由；`GET /m` 返回 `FileResponse(Path(__file__).parent / "static/m.html", media_type="text/html")`；`/api/mobile/ping`（依赖 `require_mobile_token`，`touch()` 后返回 `{"status":"ok","profile":settings.active_profile}`）；`/api/mobile/uploads`（依赖 token；读取上传文件，`item_id=uuid.uuid4().hex`，存 `uploads_dir/<item_id><suffix>`，`store.create(item_id, filename)`，`worker.enqueue(item_id)`，返回 `{"item_id": item_id, "status": "uploaded"}`）；`/api/mobile/items/{item_id}`（依赖 token；404 处理 `FileNotFoundError`；返回 `{"id", "status", "error"}`）。
  - 本机路由（仅 `mobile_enabled` 时注册，面板也只在 enabled 时显示）：`GET /api/mobile/link`（`ip` 可选；`candidates = get_lan_candidates()`；`lan_ip = select_lan_ip(candidates, ip)`；`url = access.build_url(lan_ip)`；返回 `{url, lan_ip, port, candidates, last_mobile_seen_at}`；无候选时 503 + 可读 detail）；`GET /api/mobile/qr.svg`（同 `ip` 参数，`Response(segno.make(url).svg_inline(), media_type="image/svg+xml")`）；`POST /api/mobile/token/rotate`（`access.rotate()`，返回 `{"status": "ok"}`，前端随后重新拉取 link）。`main.py` 直接 `from backend.mobile import get_lan_candidates, select_lan_ip`（测试因此 patch `backend.main.get_lan_candidates`）。
  - `__main__`：`host = settings.mobile_host if settings.mobile_enabled else "127.0.0.1"`，`port = settings.mobile_port if settings.mobile_enabled else 8000`，`uvicorn.run("backend.main:app", host=host, port=port)`。
- `backend/static/m.html`：单文件原生 HTML+CSS+JS。JS：`const token = new URLSearchParams(location.hash.slice(1)).get("token")`；所有 fetch 带 `X-Mobile-Token: token` 与 `X-Requested-With: finance-assistant`；两个隐藏 `<input type="file" accept="image/*">`，拍照 input 带 `capture="environment"`，相册 input 不带；上传后显示状态列表并每 1.5s 轮询 `/api/mobile/items/{id}`；401 提示「二维码已失效，请在电脑上刷新二维码后重新扫码」；网络错误提示「连不上电脑，请确认手机与电脑在同一 Wi-Fi、电脑应用已启动」；上传前检查 20MB 与后缀并显示可读错误。页面不引用任何外部资源。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_mobile_api.py -v`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/main.py backend/static/m.html requirements.txt config/config.toml tests/test_mobile_api.py
git commit -m "feat: 手机上传路由、二维码/局域网链接与手机拍照页"
```

---

### Task 6: 桌面收件箱接口与图片预览

**Files:**
- Modify: `backend/main.py`
- Test: `tests/test_inbox_api.py`

**Interfaces:**
- Consumes: Task 1 `InboxStore`、Task 5 `create_app`/`app.state.inbox`、基础 Task 10 `build_registry`/`ToolRegistry.execute_confirmed`、Task 12 `app.state.registry`。
- Produces:
  - `GET /api/inbox`（仅本机）→ `{"items": [InboxItem 去掉 ocr_text 的 dict]}`
  - `GET /api/inbox/{item_id}`（仅本机）→ 完整 `InboxItem` dict
  - `POST /api/inbox/{item_id}/confirm` body `{"record": {...}}` → `{"status": "confirmed"|"duplicate", "row": int|None, "message": str}`
  - `POST /api/inbox/{item_id}/reject` → `{"status": "dismissed"}`
  - `POST /api/inbox/{item_id}/retry` → `{"status": "uploaded"}`
  - `GET /api/images/{image_id}`（仅本机）→ 原图字节

- [ ] **Step 1: 写失败测试**

`tests/test_inbox_api.py`（使用本机客户端 helper `TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 50000), headers={CSRF_HEADER: CSRF_VALUE})`；fixture 建台账、映射、mobile 配置、`FakeWorker`、app）：

```python
def _pending_item(app, item_id="i1", record=None):
    app.state.inbox.create(item_id, "a.jpg")
    return app.state.inbox.update(item_id, status="pending_confirmation", record=record or {"invoice_number": "123", "invoice_code": "044"})

def test_list_excludes_ocr_text_and_detail_includes_it(app):
    _pending_item(app); app.state.inbox.update("i1", ocr_text="发票号码 123")
    local = _local(app)
    listed = local.get("/api/inbox").json()["items"][0]
    assert "ocr_text" not in listed
    detail = local.get("/api/inbox/i1").json()
    assert detail["ocr_text"] == "发票号码 123"

def test_confirm_writes_row_and_marks_confirmed(app, ledger):
    _pending_item(app)
    r = _local(app).post("/api/inbox/i1/confirm", json={"record": {"invoice_number": "123", "invoice_code": "044"}})
    data = r.json()
    assert data["status"] == "confirmed" and data["row"] == 2
    assert app.state.inbox.get("i1").status == "confirmed"
    assert load_workbook(ledger).active.max_row == 2

def test_confirm_duplicate_rejects_without_adding_row(app, ledger):
    _seed_ledger_row(ledger, ["123", "044"])
    _pending_item(app)
    data = _local(app).post("/api/inbox/i1/confirm", json={"record": {"invoice_number": "123", "invoice_code": "044"}}).json()
    assert data["status"] == "duplicate"
    assert load_workbook(ledger).active.max_row == 2
    assert app.state.inbox.get("i1").status == "pending_confirmation"

def test_confirm_audit_blocked_returns_409_and_keeps_pending(app, ledger):
    _add_bar_chart(ledger); _pending_item(app)
    r = _local(app).post("/api/inbox/i1/confirm", json={"record": {"invoice_number": "9", "invoice_code": "0"}})
    assert r.status_code == 409
    assert "图表" in r.json()["detail"] or "拒绝" in r.json()["detail"]
    assert app.state.inbox.get("i1").status == "pending_confirmation"

def test_confirm_missing_invoice_number_rejected(app, ledger):
    _pending_item(app)
    r = _local(app).post("/api/inbox/i1/confirm", json={"record": {"seller_name": "某公司"}})
    assert r.status_code in (400, 409)
    assert load_workbook(ledger).active.max_row == 1

def test_reject_and_retry(app, worker):
    _pending_item(app)
    assert _local(app).post("/api/inbox/i1/reject").json()["status"] == "dismissed"
    app.state.inbox.create("i2", "b.jpg"); app.state.inbox.update("i2", status="failed", error="x")
    assert _local(app).post("/api/inbox/i2/retry").json()["status"] == "uploaded"
    assert worker.enqueued == ["i2"]

def test_image_endpoint_serves_upload_and_rejects_unknown(app, tmp_path):
    _pending_item(app)
    uploads = tmp_path / "data/uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    (uploads / "i1.jpg").write_bytes(b"img")
    r = _local(app).get("/api/images/i1")
    assert r.status_code == 200 and r.content == b"img"
    assert _local(app).get("/api/images/nope").status_code == 404
```

测试 helper `_seed_ledger_row` 与 `_add_bar_chart` 参照基础 Task 9 的台账构造（7 列表头 + 一行/图表）。

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_inbox_api.py -v`
Expected: FAIL（路由不存在）

- [ ] **Step 3: 实现**

- 路由均挂在 `create_app` 中，环回限制由 Task 3 中间件（mobile enabled 时）与仅本机语义保证；`mobile_enabled=false` 时中间件不安装，仍按本机运行。
- `GET /api/inbox`：`[item.model_dump(exclude={"ocr_text"}) for item in store.list()]`。
- `GET /api/inbox/{item_id}`：`FileNotFoundError` → 404；返回完整 dict。
- `confirm`：
  - 取条目，404；状态必须为 `pending_confirmation`，否则 409。
  - `InvoiceRecord.model_validate(record)`，`ValidationError` → 400 `{"detail": ...}`。
  - 调用 `app.state.registry.execute_confirmed("append_invoice", validated.model_dump(mode="json"))`（基础 Task 10 的 `append_invoice` 参数模型就是 `InvoiceRecord`，直接传字段）。
  - 解析返回 JSON：含 `"error"` → HTTP 409 `{"detail": ...}`，条目不变；`status=="written"` → `store.update(item_id, status="confirmed", record=..., written_row=row, message=message, error=None)` 返回 `{"status":"confirmed","row":row,"message":message}`；`status=="duplicate"` → `store.update(item_id, duplicate=...)`（不改变状态，保留 `message`），返回 `{"status":"duplicate","row":row,"message":message}`。捕获 `ToolError` → 409 可读错误。
- `reject`：404/409 同 confirm 状态检查；`store.update(item_id, status="dismissed", message="用户已放弃", error=None)`。
- `retry`：仅 `failed` 才允许，否则 409；`store.update(item_id, status="uploaded", error=None, message=None)` 后 `worker.enqueue(item_id)`。
- `GET /api/images/{image_id}`：校验 `image_id` 匹配 `^[A-Za-z0-9_-]{1,64}$`（否则 404）；用 `uploads_dir.glob(f"{image_id}.*")` 找文件；找不到 404；`FileResponse`；不返回目录信息。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_inbox_api.py -v`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/main.py tests/test_inbox_api.py
git commit -m "feat: 桌面收件箱列表、确认/放弃/重试与图片预览接口"
```

---

### Task 7: 桌面端手机上传面板与请求头

**Files:**
- Modify: `frontend/src/api.js`, `frontend/src/App.vue`, `frontend/src/components/InvoiceConfirmCard.vue`（如需显示 duplicate/error）
- Create: `frontend/src/components/MobileUploadPanel.vue`
- 验证：`cd frontend && npm run build`

**Interfaces:**
- Consumes: 基础 Task 14 的 `api.js` 函数与组件、Task 5/6 的 HTTP 契约。
- Produces:
  - `api.js`：统一 `request(path, options)` 时加 `X-Requested-With: finance-assistant`；新增导出 `getMobileLink(ip?)`、`rotateMobileToken()`、`listInbox()`、`getInboxItem(id)`、`confirmInboxItem(id, record)`、`rejectInboxItem(id)`、`retryInboxItem(id)`、`inboxImageUrl(imageId)`
  - `MobileUploadPanel.vue`：`props` 无；`emits: ["open-item"]`；`open-item` 负载为收件箱条目对象
  - `App.vue` 增加 `<MobileUploadPanel @open-item="openInboxItem" />` 与收件箱确认卡片绑定

- [ ] **Step 1: 修改 `api.js`**

- 抽出 `request(path, { method = "GET", body, headers = {}, raw = false } = {})`：默认头 `{"X-Requested-With": "finance-assistant", ...headers}`；`body` 为 `FormData` 时不设置 `Content-Type`，否则 `JSON.stringify` 并设 `application/json`；非 2xx 读取 `detail` 并 `throw new Error(detail || status)`；`raw` 用于 SVG/文本（如需要）。
- 把现有函数改为使用 `request`；新增上述八个函数，路径与 Task 5/6 一致（`getMobileLink(ip)` 拼 `?ip=`；`inboxImageUrl` 直接返回 `/api/images/${id}`）。

- [ ] **Step 2: 实现 `MobileUploadPanel.vue`**

- 挂载时 `refresh()`：并行 `getMobileLink()` 与 `listInbox()`；`setInterval(refresh, 2000)`，卸载清除。
- 显示：
  - 标题「手机上传」；二维码 `<img :src="qrSrc">`（`qrSrc` = `/api/mobile/qr.svg?ip=${selectedIp}&t=${cacheBust}`，无候选时显示提示）；
  - 链接文本（`link.url`）+ 「复制」按钮（`navigator.clipboard.writeText`）+ 「刷新二维码」按钮（`await rotateMobileToken(); await refresh()`）；
  - 多候选时 `<select v-model="selectedIp">`，切换后更新 link 与 QR；
  - 连接状态：`link.last_mobile_seen_at ? "手机已连接（上次：" + ... + "）" : "等待手机扫码"`；
  - 收件箱列表：每条显示 `inboxImageUrl(item.id)` 缩略图、`created_at` 时间、`record?.seller_name`/`record?.total` 摘要、状态中文徽标（`uploaded/processing：识别中`、`pending_confirmation：待确认`、`failed：识别失败`、`confirmed：已写入`、`dismissed：已忽略`）；点击条目 `emit("open-item", item)`；`failed` 条目显示「重试」按钮调用 `retryInboxItem(item.id)` 后刷新。
- 请求失败时在面板内显示可读错误，不抛出未捕获异常。

- [ ] **Step 3: 接入 `App.vue`**

- 右侧栏加入 `<MobileUploadPanel @open-item="openInboxItem" />`。
- 状态 `inboxTarget`（`{ action_id, tool: "append_invoice", preview }`）与 `inboxMessage`。
- `openInboxItem(item)`：`detail = await getInboxItem(item.id)`；`inboxTarget = { action_id: item.id, tool: "append_invoice", preview: detail.record || {} }`；清空消息。
- 模板在现有聊天确认卡片之外，增加针对 `inboxTarget` 的 `InvoiceConfirmCard`（或复用同组件一次）；`@confirm="confirmInbox"`、`@reject="rejectInbox"`：
  - `confirmInbox(record)` → `res = await confirmInboxItem(inboxTarget.action_id, record)`；`res.status === "confirmed"` 时清空 `inboxTarget` 并刷新列表（面板轮询也会更新）；`status === "duplicate"` 时保留卡片并显示 `res.message`；捕获错误显示在卡片/面板。
  - `rejectInbox` → `await rejectInboxItem(id)`；清空 `inboxTarget`。
- `InvoiceConfirmCard` 若现有 props 需要 `pending` 的 `preview`，按现有实现复用；增加/透传可选 `message` 显示重复与错误文本。

- [ ] **Step 4: 构建验证**

Run: `cd frontend && npm install && npm run build`
Expected: 退出码 0，生成 `frontend/dist/index.html`

- [ ] **Step 5: 手工冒烟（记录结果）**

Run: `python -m backend.main`；浏览器 `http://127.0.0.1:8000`：
1. 右侧出现「手机上传」面板与二维码/链接，候选地址可切换。
2. 同一 Wi-Fi 手机扫码打开页面，直接「拍照」上传一张发票；桌面收件箱出现条目，状态变为「待确认」。
3. 打开条目，确认卡片可编辑；确认后台账多一行、条目变「已写入」。
4. 上传一张非发票截图 → 条目「识别失败」或无待确认、无新增行。
5. 上传重复发票 → 卡片/确认结果提示已存在，不新增行。
6. 点「刷新二维码」→ 手机旧页面再次上传被拒（401 提示）。

- [ ] **Step 6: 提交**

```bash
git add frontend/src/api.js frontend/src/App.vue frontend/src/components/MobileUploadPanel.vue frontend/src/components/InvoiceConfirmCard.vue
git commit -m "feat: 桌面手机上传面板与收件箱确认交互"
```

---

### Task 8: 文档与真实手机端到端验收

**Files:**
- Modify: `README.md`, `docs/learning-notes.md`, `docs/smoke-checklist.md`
- Test: 手工验收（真实手机、真实台账副本、真实发票）

**Interfaces:** 无新代码接口。

- [ ] **Step 1: 更新 README**

增加「手机拍照上传」一节：适用前提（同一可控局域网、电脑应用运行、电脑不能装网盘/微信也能用）、配置（`[mobile]` 与 `[storage].inbox_dir`，如何关闭）、使用步骤（启动 `python -m backend.main` → 桌面面板扫码 → 手机拍照/选图自动上传 → 桌面收件箱确认）、防火墙与常见问题（打不开：同 Wi-Fi / Windows 防火墙允许 Python / 客户端隔离 / 多网卡下拉选地址；401：刷新二维码重新扫；HEIC/超大文件提示）、隐私边界（图片仅局域网与本地 OCR，云端只收 OCR 文本，手机端不确认）、与 MCP 的关系（暂不作为上传通道，列为后续学习项）。

- [ ] **Step 2: 更新学习笔记**

在 `docs/learning-notes.md` 增加：局域网二维码/令牌配对的取舍（为何不用 MCP/隧道/邮箱）、Host 校验与 DNS 重绑定、CSRF 自定义头、`ledger_lock` 与线程安全、手机端原生 HTML 页面为何不引入 Vue Router/PWA；各写「解决了什么 / 为什么选它 / 不选什么」。

- [ ] **Step 3: 更新验收清单并真实执行**

在 `docs/smoke-checklist.md` 追加并存结果：
1. 同 Wi-Fi 手机扫码进入 `/m`，页面显示已连接。
2. 连续拍 3 张真实发票 → 桌面收件箱 3 条，逐条确认后台账各多一行，字段人工核对。
3. 非发票截图 → `failed`/无待确认，无新增行。
4. 重复上传同一张 → 提示已存在，不新增行。
5. 台账含图表（副本）→ 确认被拒、原文件不变。
6. 刷新二维码后旧手机页面上传 → 401 提示重新扫码。
7. 关闭电脑应用后手机上传 → 显示连不上电脑的可读提示。
8. 桌面会话/设置/图片接口用手机浏览器直接访问 IP → 403。
9. 切换 `ollama` profile 后再传一张，记录小模型抽取/工具稳定性差异（如有）。

- [ ] **Step 4: 提交**

```bash
git add README.md docs/learning-notes.md docs/smoke-checklist.md
git commit -m "docs: 手机拍照上传说明、学习笔记与验收清单"
```

---

## 任务依赖顺序

Task 1 → Task 2 → Task 3 → Task 4 → Task 5 → Task 6 → Task 7 → Task 8。

其中 Task 1 完成后 Task 2/3 可并行；Task 4 依赖 Task 1；Task 5 依赖 Task 1/3/4；Task 6 依赖 Task 1/5；Task 7 依赖 Task 5/6；Task 8 最后。
