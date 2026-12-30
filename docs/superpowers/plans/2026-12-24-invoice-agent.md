# 财务小助手 Agent 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 `D:\Code\Private\Finance_Assistant` 从零实现一个本地网页应用：拖入发票图片 → 本地 OCR + 大模型抽取 → 人工确认 → 追加一行到已有 Excel 台账，并带手写 agent 循环、可切换的云端/本地模型、可同步的会话文件与评测集。

**Architecture:** 手写 agent 内核（消息 → provider → tool_calls → 执行工具 → 回填 → 循环），provider 统一走 OpenAI 兼容 `/v1/chat/completions`；FastAPI 提供 API 与静态托管，Vue 3 + Vite 单页做拖拽/聊天/确认卡片；发票工具与台账读写放在 `backend/invoice/`，会话以 JSONL + `handoff.md` 落盘。

**Tech Stack:** Python 3.11+、FastAPI + uvicorn、pydantic v2、requests、openpyxl、RapidOCR (onnxruntime)、pytest；Vue 3 + Vite（纯 JS）。

**Spec:** `docs/superpowers/specs/2026-12-24-invoice-agent-design.md`

**2026-12-28 增补：**
- 手机拍照上传（同一可控局域网手机网页 + 独立收件箱）作为独立增补实施，见设计 `docs/superpowers/specs/2026-12-28-mobile-upload-design.md` 与计划 `docs/superpowers/plans/2026-12-28-mobile-upload.md`。
- Windows 便携 EXE 打包（M6）作为独立里程碑实施，见设计 `docs/superpowers/specs/2026-12-28-exe-packaging-design.md` 与计划 `docs/superpowers/plans/2026-12-28-exe-packaging.md`。

执行顺序：本计划先完成基础应用（Task 1–16），再执行手机上传增补计划（8 个任务），最后执行 EXE 打包计划（4 个任务）。

## Global Constraints

- 平台 Windows，本地单用户，localhost；Python 3.11+（用 stdlib `tomllib`）；Node.js 用于前端构建。
- 全部模型统一走 OpenAI 兼容 `/v1/chat/completions`，**非流式**，支持 `tools` / `tool_calls`。换模型只改配置。
- 字段名统一英文 snake_case，同一套 key 用于 `InvoiceRecord`、给 LLM 的 JSON schema、`column_mapping.yaml`、`gold.json`；中文标签只用于界面与提示词说明。
- 去重键 = `(invoice_code or "", invoice_number)`；去重由服务端在写入前强制；`invoice_number` 为空拒绝写入。
- 隐私模式：`local_only` / `cloud_text`（默认）/ `cloud_image`。v1 只实现前两条；`cloud_image` 直接报配置错误。图片永不发给云端模型。
- 台账只追加一行，不改表头、不改其它行、不改工作表结构；写前审计 + 每次写前备份到 `data/backups/<name>-<YYYYMMDD-HHMMSS>.xlsx`。
- 审计发现宏（`.xlsm`）/图表/透视表/图片 → 拒绝写入；合并单元格/公式 → 警告并列出位置。
- `.gitignore` 必须排除：`data/`、`config/secrets.env`、`config/config.local.toml`、`*.xlsx`、`*.xlsm`、`.venv/`、`__pycache__/`、`.pytest_cache/`、`frontend/node_modules/`、`frontend/dist/`。
- `config/config.toml` 进 git（profiles/默认值）；机器相关的 `active.profile`、`sheet.path`、`storage.*` 写 `config/config.local.toml`（不进 git）。
- 不引用、不复用 `appapiautotest` 仓库的任何代码。
- 手机拍照上传（2026-12-28 增补）：仅同一可控局域网；应用由中间件限制局域网请求只能访问手机路由；图片不经过云端；台账写入与 OCR/provider 需线程安全；详见增补设计。
- Windows 便携 EXE 打包（2026-12-28 增补）：目标机器无需 Python/Node；只读资源来自 PyInstaller 资源目录，配置/密钥/数据/台账必须外置可写目录；`build/`、`release/` 不进 git；详见打包增补设计。

## 2026-12-28 增补对基础计划的影响面

增补计划会在完成基础应用后修改以下基础任务产出的文件/接口（本计划任务保持基础功能不变）：

- Task 1 `backend/config.py`：追加 `mobile_enabled` / `mobile_host` / `mobile_port` / `inbox_dir`，新增 `[mobile]` 与 `[storage].inbox_dir` 解析。
- Task 2 `backend/providers/openai_compat.py`：`chat()` 加线程锁（或等价线程安全措施）。
- Task 7 `backend/invoice/ocr.py`：`CachedOcrEngine.recognize` 加锁。
- Task 9 `backend/invoice/sheet.py`：`append_record` 整段包进应用级 `ledger_lock`。
- Task 12 `backend/main.py`：`create_app` 增加收件箱/后台 worker/手机路由与访问中间件；`__main__` 绑定地址改由 `[mobile]` 决定。
- Task 13：环回写接口要求 `X-Requested-With: finance-assistant`（前端与测试带该头）；确认 `append_invoice` 时参数为直接记录字段。
- Task 14 `frontend/`：新增 `MobileUploadPanel`，`api.js` 统一带自定义请求头。

EXE 打包计划在基础计划与手机上传计划完成后修改：

- Task 1 `backend/config.py`：`load_settings` 默认根改为 `get_app_root()`；`backend/main.py` 的 `create_app` 未传 settings 时先 `ensure_user_layout()`。
- Task 12/14 `backend/main.py`：前端 `frontend/dist` 与手机页 `m.html` 的路径改用 `resource_path(...)`，不再直接拼项目根。
- 新增 `backend/paths.py`、`exe_packaging/`、`scripts/build_exe.py`、`requirements-build.txt`；`.gitignore` 增加 `build/`、`release/`。

## Review Focus

1. **非发票图片**（收据、截图、空白页）→ 必须明确回「未识别到发票字段」，且**不得写入空行**。测试落到 Task 8（抽取失败返回 error）与 Task 9（`invoice_number` 为空拒写）。
2. **同一张发票重复拖入** → 第二行不得写入，卡片显示「已存在」。测试落到 Task 9（`test_append_record_rejects_duplicate`）与 Task 10（重复时工具结果）。
3. **台账含图表/宏/合并单元格** → 写入被拦或警告，不能静默丢内容。测试落到 Task 9（`test_audit_blocks_on_charts`、`test_append_refuses_when_audit_blocked`、`test_audit_reports_merged_cells_and_formulas_as_warnings`）。
4. **隐私/配置错配**（`local_only` 下选了云端 profile、`cloud_image`、缺 API Key）→ 明确报错，不静默降级、不发请求。测试落到 Task 1。
5. **模型返回坏数据**（tool_call arguments 不是 JSON、抽取 JSON 非法）→ 不崩、错误可读、不写脏数据。测试落到 Task 3（argument 解析失败）与 Task 8（重试后仍失败返回 error）。

---

### Task 1: 项目骨架与分层配置加载

**Files:**
- Create: `.gitignore`, `requirements.txt`, `pytest.ini`, `README.md`（仅骨架）、`backend/__init__.py`, `backend/config.py`, `config/config.toml`, `config/config.local.toml.example`, `config/column_mapping.yaml`, `tests/test_config.py`

**Interfaces:**
- Produces:
  - `class ConfigError(Exception)`
  - `class Profile(BaseModel)`: `base_url: str`, `model: str`, `api_key_env: str = ""`, `location: Literal["cloud", "local"]`
  - `class Settings(BaseModel)`: `root: Path`, `active_profile: str`, `profiles: dict[str, Profile]`, `privacy_mode: Literal["local_only", "cloud_text", "cloud_image"]`, `sheet_path: str`, `sheet_name: str`, `header_row: int`, `max_turns: int`, `sessions_dir: Path`, `uploads_dir: Path`, `backups_dir: Path`, `eval_dir: Path`；方法 `profile() -> Profile`、`api_key() -> str`、`check_privacy() -> None`
  - `def load_settings(root: Path | None = None) -> Settings`
  - `def write_local_overrides(root: Path, patch: dict) -> None`

- [ ] **Step 1: 写失败测试**

`tests/test_config.py`，用 `tmp_path` 造最小 `config/config.toml`：

```python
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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_config.py -v`
Expected: FAIL（`ModuleNotFoundError: backend.config`）

- [ ] **Step 3: 实现骨架与配置加载**

`backend/config.py`：
- `load_settings` 读 `config/config.toml`（`tomllib`），存在 `config/config.local.toml` 时**递归按 key 合并**（local 叶子优先）；把扁平结构映射到 `Settings` 字段（`active.profile` → `active_profile`，`privacy.mode` → `privacy_mode`，`sheet.path/header_row`、`agent.max_turns`、`storage.*` 解析为相对 `root` 的 `Path`）。
- `api_key()`：先读 `os.environ[api_key_env]`，再读 `config/secrets.env`（逐行 `KEY=VALUE`，忽略 `#` 与空行）；`api_key_env` 为空（Ollama）返回 `""`。
- `check_privacy()`：`privacy_mode == "cloud_image"` → `ConfigError("v1 未实现 cloud_image")`；`privacy_mode == "local_only"` 且 `profile().location == "cloud"` → `ConfigError(f"profile '{name}' 是云端，local_only 模式下不可用")`。
- `write_local_overrides`：读现有 local toml，按顶层 section 合并 patch，整体重写（`tomllib` 只读，用 `tomli_w` 或手写小序列化器——只用字符串/整数，手写足够）。

`requirements.txt`：`fastapi`、`uvicorn[standard]`、`pydantic>=2`、`requests`、`python-multipart`、`openpyxl`、`rapidocr_onnxruntime`、`pytest`。
`pytest.ini`：`[pytest]` 下 `testpaths = tests`、`pythonpath = .`、`markers = integration: 需要真实 OCR 模型或真实模型 API`。
`.gitignore` 按 Global Constraints 列出的清单。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_config.py -v`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add .gitignore requirements.txt pytest.ini README.md backend/__init__.py backend/config.py config/ tests/test_config.py
git commit -m "feat: 项目骨架与分层配置加载（config.local 覆盖 + 隐私校验）"
```

---

### Task 2: OpenAI 兼容 provider 客户端

**Files:**
- Create: `backend/providers/__init__.py`, `backend/providers/openai_compat.py`, `tests/test_openai_compat.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class ToolCall`: `id: str`, `name: str`, `arguments: str`（原始字符串，不预解析）
  - `@dataclass class ChatReply`: `content: str | None`, `tool_calls: list[ToolCall]`, `raw: dict`
  - `class ProviderError(Exception)`：属性 `status_code: int | None`
  - `class OpenAICompatProvider`: `__init__(self, base_url: str, api_key: str, model: str, timeout: float = 60.0, http: requests.Session | None = None)`；`def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ChatReply`

- [ ] **Step 1: 写失败测试**

`tests/test_openai_compat.py`，用 `DummyHttp` 记录 `post(url, json=..., headers=..., timeout=...)`：

```python
def test_chat_parses_content_and_tool_calls():
    http = DummyHttp({"choices": [{"message": {
        "content": None,
        "tool_calls": [{"id": "call_1", "type": "function",
                        "function": {"name": "parse_invoice", "arguments": '{"image_id": "abc"}'}}],
    }, "finish_reason": "tool_calls"}], "usage": {"total_tokens": 12}})
    p = OpenAICompatProvider("http://h/v1", "k", "m", http=http)
    reply = p.chat([{"role": "user", "content": "hi"}])
    assert reply.content is None
    assert reply.tool_calls == [ToolCall("call_1", "parse_invoice", '{"image_id": "abc"}')]
    assert reply.raw["choices"][0]["finish_reason"] == "tool_calls"

def test_request_payload_and_auth_header():
    http = DummyHttp(_text_reply("ok"))
    p = OpenAICompatProvider("http://h/v1", "secret", "gpt-x", http=http)
    p.chat([{"role": "user", "content": "hi"}], tools=[{"type": "function"}])
    assert http.last_url == "http://h/v1/chat/completions"
    assert http.last_headers["Authorization"] == "Bearer secret"
    assert http.last_json["model"] == "gpt-x"
    assert http.last_json["tools"] == [{"type": "function"}]
    assert http.last_json["stream"] is False

def test_non_2xx_raises_provider_error_with_status_and_snippet():
    http = DummyHttp({"error": "bad key"}, status=401)
    with pytest.raises(ProviderError, match="401"):
        OpenAICompatProvider("http://h/v1", "k", "m", http=http).chat([{"role": "user", "content": "hi"}])

def test_missing_tool_calls_key_returns_empty_list():
    http = DummyHttp(_text_reply("hello"))
    reply = OpenAICompatProvider("http://h/v1", "", "m", http=http).chat([{"role": "user", "content": "hi"}])
    assert reply.content == "hello" and reply.tool_calls == []

def test_empty_api_key_sends_no_auth_header():
    http = DummyHttp(_text_reply("ok"))
    OpenAICompatProvider("http://localhost:11434/v1", "", "qwen", http=http).chat([{"role": "user", "content": "hi"}])
    assert "Authorization" not in http.last_headers
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_openai_compat.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现 provider**

`chat()` 组装 `{"model", "messages", "stream": False}`，`tools` 非空才加；`json=` 提交；`raise_for_status` 改为手动判断，`ProviderError(f"{status}: {body[:300]}")`。解析 `choices[0].message`：`content` 可能为 `None`，`tool_calls` 可能缺失。`arguments` 原样保留字符串（解析留给工具注册表）。`http` 默认 `requests.Session()`。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_openai_compat.py -v`
Expected: PASS（5 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/providers tests/test_openai_compat.py
git commit -m "feat: OpenAI 兼容 provider（tools/tool_calls 解析与错误包装）"
```

---

### Task 3: 工具注册表与确认闸门机制

**Files:**
- Create: `backend/agent/__init__.py`, `backend/agent/tools.py`, `tests/test_tools.py`

**Interfaces:**
- Produces:
  - `@dataclass class ToolResult`: `content: str`, `pending: PendingAction | None = None`
  - `@dataclass class PendingAction`: `action_id: str`, `tool: str`, `arguments: dict`, `tool_call_id: str`
  - `class ToolError(Exception)`
  - `class ToolSpec`: `name: str`, `description: str`, `args_model: type[BaseModel] | None`, `fn: Callable[[Any], str]`, `requires_confirmation: bool`
  - `class ToolRegistry`: `register(self, name: str, description: str, args_model: type[BaseModel] | None = None, *, requires_confirmation: bool = False)`（返回装饰器）；`schemas(self) -> list[dict]`；`execute(self, name: str, arguments: str | dict, tool_call_id: str = "") -> ToolResult`；`execute_confirmed(self, name: str, arguments: dict) -> ToolResult`；`take_pending(self, action_id: str) -> PendingAction | None`

- [ ] **Step 1: 写失败测试**

```python
class EchoArgs(BaseModel):
    text: str

def test_schemas_expose_function_shape():
    reg = ToolRegistry()
    @reg.register("echo", "回显文本", EchoArgs)
    def echo(a: EchoArgs) -> str: return a.text
    schema = reg.schemas()[0]
    assert schema["type"] == "function"
    assert schema["function"]["name"] == "echo"
    assert schema["function"]["description"] == "回显文本"
    assert schema["function"]["parameters"]["properties"]["text"]["type"] == "string"

def test_execute_calls_fn_and_returns_content():
    reg = ToolRegistry()
    @reg.register("echo", "回显文本", EchoArgs)
    def echo(a: EchoArgs) -> str: return a.text
    assert reg.execute("echo", '{"text": "你好"}').content == "你好"

def test_execute_reports_readable_error_on_bad_arguments():
    # Review Focus 5：arguments 不是 JSON / 缺字段
    with pytest.raises(ToolError, match="echo"):
        reg.execute("echo", "{not json")
    with pytest.raises(ToolError, match="text"):
        reg.execute("echo", "{}")

def test_confirmation_tool_returns_pending_without_calling_fn():
    calls = []
    reg = ToolRegistry()
    @reg.register("append_invoice", "写台账", EchoArgs, requires_confirmation=True)
    def append(a: EchoArgs) -> str: calls.append(a.text); return "written"
    res = reg.execute("append_invoice", '{"text": "row"}', tool_call_id="call_9")
    assert calls == []
    assert res.pending is not None
    assert res.pending.tool == "append_invoice"
    assert res.pending.arguments == {"text": "row"}
    assert res.pending.tool_call_id == "call_9"

def test_execute_confirmed_runs_fn_and_take_pending_removes_it():
    reg = ToolRegistry()
    @reg.register("append_invoice", "写台账", EchoArgs, requires_confirmation=True)
    def append(a: EchoArgs) -> str: return "written"
    pending = reg.execute("append_invoice", '{"text": "row"}').pending
    assert reg.execute_confirmed("append_invoice", {"text": "row"}).content == "written"
    assert reg.take_pending(pending.action_id) is not None
    assert reg.take_pending("nope") is None

def test_unknown_tool_raises():
    with pytest.raises(ToolError, match="未知工具"):
        reg.execute("nope", "{}")
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_tools.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现注册表**

- `schemas()` 用 `args_model.model_json_schema()` 包成 `{"type":"function","function":{"name","description","parameters": schema}}`；去掉 pydantic 生成的 `title` 噪音（可选）。
- `execute`：名字未知 → `ToolError("未知工具: x")`；`arguments` 是字符串先 `json.loads`，失败 → `ToolError(f"{name}: 参数不是合法 JSON")`；pydantic 校验失败 → `ToolError(f"{name}: {err}")`；`requires_confirmation` → 生成 `action_id = uuid4().hex`，存进内部 dict，返回 `ToolResult(content='{"status": "pending_confirmation"}', pending=PendingAction(...))`，不调用 fn。
- `execute_confirmed`：直接校验并调用 fn（确认后不再二次拦截）。
- 工具 fn 抛异常 → 包成 `ToolError(f"{name}: {exc}")`，让循环把错误文本回填给模型。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_tools.py -v`
Expected: PASS（6 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/agent/__init__.py backend/agent/tools.py tests/test_tools.py
git commit -m "feat: 工具注册表与人工确认闸门"
```

---

### Task 4: 手写 agent 循环

**Files:**
- Create: `backend/agent/loop.py`, `tests/test_agent_loop.py`, `tests/conftest.py`

**Interfaces:**
- Consumes: Task 2 `ChatReply` / `ToolCall`（协议：`.content`、`.tool_calls`）、Task 3 `ToolRegistry.execute(name, arguments, tool_call_id)` 与 `PendingAction`。
- Produces:
  - `SYSTEM_PROMPT: str`
  - `@dataclass class LoopOutcome`: `content: str | None`, `messages: list[dict]`, `pending: PendingAction | None`
  - `class AgentLoop`: `__init__(self, provider: Any, registry: ToolRegistry, max_turns: int = 8, system_prompt: str = SYSTEM_PROMPT)`；`run(self, messages: list[dict]) -> LoopOutcome`（**原地 append 到传入的 list 并返回同一个 list**）

- [ ] **Step 1: 写失败测试**

先在 `tests/conftest.py` 放三个后续任务共用的测试替身：

```python
class ScriptedProvider:
    """按顺序返回预设 ChatReply；calls 记录被调用次数。"""
    def __init__(self, replies): self._replies = list(replies); self.calls = 0
    def chat(self, messages, tools=None):
        reply = self._replies[min(self.calls, len(self._replies) - 1)]
        self.calls += 1
        return reply

class FakeEngine:
    def __init__(self, lines=None): self.lines = lines or ["发票号码 12345678"]; self.calls = 0
    def recognize(self, image_path): self.calls += 1; return list(self.lines)
```

`tests/test_agent_loop.py` 里 `ScriptedProvider` 按顺序返回预设 `ChatReply`：

```python
def test_returns_content_when_no_tool_calls():
    out = AgentLoop(ScriptedProvider([ChatReply("你好", [], {})]), ToolRegistry()).run(
        [{"role": "user", "content": "hi"}])
    assert out.content == "你好" and out.pending is None
    assert [m["role"] for m in out.messages] == ["user", "assistant"]

def test_executes_tool_and_feeds_result_back():
    provider = ScriptedProvider([
        ChatReply(None, [ToolCall("c1", "echo", '{"text": "hi"}')], {}),
        ChatReply("完成", [], {}),
    ])
    reg = ToolRegistry()
    @reg.register("echo", "回显", EchoArgs)
    def echo(a): return a.text
    out = AgentLoop(provider, reg).run([{"role": "user", "content": "hi"}])
    assert out.content == "完成"
    tool_msgs = [m for m in out.messages if m["role"] == "tool"]
    assert tool_msgs[0]["tool_call_id"] == "c1"
    assert tool_msgs[0]["content"] == "hi"
    assert out.messages[1]["tool_calls"][0]["id"] == "c1"

def test_stops_after_max_turns_with_readable_message():
    always_tool = ScriptedProvider([ChatReply(None, [ToolCall("c", "echo", '{"text":"x"}')], {})] * 5)
    out = AgentLoop(always_tool, reg, max_turns=2).run([{"role": "user", "content": "hi"}])
    assert "工具调用轮数" in out.content

def test_returns_pending_and_does_not_call_provider_again():
    provider = ScriptedProvider([
        ChatReply(None, [ToolCall("c1", "append_invoice", '{"text": "x"}')], {}),
        ChatReply("不应被调用", [], {}),
    ])
    out = AgentLoop(provider, reg_with_confirm_tool).run([{"role": "user", "content": "hi"}])
    assert out.pending is not None and out.content is None
    assert provider.calls == 1

def test_tool_errors_are_fed_back_as_text_not_raised():
    provider = ScriptedProvider([
        ChatReply(None, [ToolCall("c1", "echo", "{bad json")], {}),
        ChatReply("我改用正确参数", [], {}),
    ])
    out = AgentLoop(provider, reg).run([{"role": "user", "content": "hi"}])
    assert out.content == "我改用正确参数"
    assert "参数" in [m for m in out.messages if m["role"] == "tool"][0]["content"]
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_agent_loop.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现循环**

- 若 `messages[0]` 不是 system，则插入 `{"role": "system", "content": system_prompt}`。
- 每轮：`reply = provider.chat(messages, tools=registry.schemas())`；无 `tool_calls` → append assistant 文本消息，返回 `LoopOutcome(reply.content, messages, None)`。
- 有 `tool_calls` → append assistant 消息（含 `tool_calls` 原始结构：`[{"id","type":"function","function":{"name","arguments"}}]`，`content` 可为 `None`）；逐个 `registry.execute(...)`；捕获 `ToolError` 转成文本；append `{"role": "tool", "tool_call_id": ..., "content": result.content}`；任一结果 `pending` 不为空 → 立即返回 `LoopOutcome(None, messages, pending)`。
- 轮数用尽 → append assistant 文本「已达到单轮工具调用轮数上限（N），请继续描述或调整」并返回。
- `SYSTEM_PROMPT` 写清：你是财务发票助手；只通过工具读写数据；抽取不到字段不要编造；写台账前用 `find_invoice` 查重；`append_invoice` 需要用户确认，工具返回 pending 时停止并说明。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_agent_loop.py -v`
Expected: PASS（5 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/agent/loop.py tests/test_agent_loop.py
git commit -m "feat: 手写 agent 循环（工具轮转、确认暂停、轮数上限）"
```

---

### Task 5: 会话持久化

**Files:**
- Create: `backend/agent/session.py`, `tests/test_session.py`

**Interfaces:**
- Produces:
  - `class SessionStore`: `__init__(self, root: Path)`；`create(self, title: str, profile: str, model: str) -> str`（返回 `session_id`）；`list(self) -> list[dict]`（每项 `{"id","title","created_at","updated_at","profile","model"}`，按 `updated_at` 倒序）；`append(self, session_id: str, entry: dict) -> None`；`messages(self, session_id: str) -> list[dict]`；`write_handoff(self, session_id: str, markdown: str) -> Path`；`read_handoff(self, session_id: str) -> str | None`

- [ ] **Step 1: 写失败测试**

```python
def test_create_and_list_sessions(tmp_path):
    store = SessionStore(tmp_path)
    sid = store.create("归档 12 月发票", "deepseek", "deepseek-chat")
    items = store.list()
    assert items[0]["id"] == sid and items[0]["title"] == "归档 12 月发票"
    assert (tmp_path / sid / "meta.json").exists()

def test_append_and_load_messages_roundtrip_utf8(tmp_path):
    store = SessionStore(tmp_path)
    sid = store.create("t", "deepseek", "deepseek-chat")
    store.append(sid, {"role": "user", "content": "发票 金额 ¥1,234.50"})
    store.append(sid, {"role": "assistant", "content": "好的"})
    msgs = store.messages(sid)
    assert msgs[0]["content"] == "发票 金额 ¥1,234.50"
    assert len((tmp_path / sid / "messages.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    assert store.list()[0]["updated_at"] >= store.list()[0]["created_at"]

def test_handoff_write_and_read(tmp_path):
    store = SessionStore(tmp_path)
    sid = store.create("t", "deepseek", "deepseek-chat")
    path = store.write_handoff(sid, "# 交接\n- 已归档 2 张")
    assert path.name == "handoff.md"
    assert store.read_handoff(sid).startswith("# 交接")

def test_unknown_session_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        SessionStore(tmp_path).messages("nope")
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_session.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现 SessionStore**

`session_id` = `YYYYMMDD-HHMMSS-<6位随机hex>`；`meta.json` 用 `json.dump(ensure_ascii=False, indent=2)`；`messages.jsonl` 逐行 `json.dumps(ensure_ascii=False)`；`append` 后更新 `meta.json` 的 `updated_at`。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_session.py -v`
Expected: PASS（4 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/agent/session.py tests/test_session.py
git commit -m "feat: 会话 JSONL 持久化与 handoff 文件"
```

---

### Task 6: InvoiceRecord 与字段归一化

**Files:**
- Create: `backend/invoice/__init__.py`, `backend/invoice/schema.py`, `tests/test_invoice_schema.py`

**Interfaces:**
- Produces:
  - `class InvoiceRecord(BaseModel)`（`model_config = ConfigDict(extra="forbid")`）：`invoice_type`, `invoice_code`, `invoice_number`, `issue_date`, `buyer_name`, `buyer_tax_id`, `seller_name`, `seller_tax_id`, `items` 均为 `str | None = None`；`amount_excl_tax`, `tax_amount`, `total` 为 `Decimal | None = None`；`tax_rate: str | None = None`
  - `FIELD_LABELS: dict[str, str]`（英文字段 → 中文标签，13 个字段全覆盖）
  - `def normalize_date(value: Any) -> str | None`、`def normalize_amount(value: Any) -> Decimal | None`、`def normalize_tax_rate(value: Any) -> str | None`

- [ ] **Step 1: 写失败测试**

```python
@pytest.mark.parametrize("raw,expected", [
    ("2026年1月5日", "2026-01-05"), ("2026/01/05", "2026-01-05"),
    ("2026-1-5", "2026-01-05"), (" 20260105 ", "2026-01-05"), ("", None), ("不详", None),
])
def test_normalize_date(raw, expected):
    assert normalize_date(raw) == expected

@pytest.mark.parametrize("raw,expected", [
    ("¥1,234.50", Decimal("1234.50")), ("１２３４.５", Decimal("1234.50")),
    (1234.5, Decimal("1234.50")), ("-12.30", Decimal("-12.30")), ("", None), ("ab", None),
])
def test_normalize_amount(raw, expected):
    assert normalize_amount(raw) == expected

@pytest.mark.parametrize("raw,expected", [
    (0.13, "13%"), ("13%", "13%"), ("13", "13%"), ("3％", "3%"), ("免税", "免税"), ("", None),
])
def test_normalize_tax_rate(raw, expected):
    assert normalize_tax_rate(raw) == expected

def test_record_normalizes_on_construction():
    r = InvoiceRecord(invoice_number="123", issue_date="2026年1月5日",
                      amount_excl_tax="1,000.00", total="1130", tax_rate=0.13)
    assert r.issue_date == "2026-01-05"
    assert r.amount_excl_tax == Decimal("1000.00")
    assert r.tax_rate == "13%"

def test_record_forbids_unknown_fields():
    with pytest.raises(ValidationError):
        InvoiceRecord(ینی="x")

def test_field_labels_cover_every_field():
    assert set(FIELD_LABELS) == set(InvoiceRecord.model_fields)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_invoice_schema.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现 schema**

- 日期：去空白、全角数字转半角、`年/月/日` 与 `/`、`.` 统一成 `-`，8 位纯数字按 `YYYYMMDD`，用 `datetime.strptime` 校验，失败返回 `None`。
- 金额：去 `¥`、`￥`、`,`、`元`、空白，全角转半角，`Decimal(str(value))` 后 `quantize(Decimal("0.01"))`，非法返回 `None`。
- 税率：`Decimal` 且 `<= 1` → `f"{v*100:g}%"`；数字字符串/带 `%` 或全角 `％` → 统一 `"%"`
- 三个 `field_validator(mode="before")` 挂到对应字段。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_invoice_schema.py -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add backend/invoice/__init__.py backend/invoice/schema.py tests/test_invoice_schema.py
git commit -m "feat: InvoiceRecord 字段模型与日期/金额/税率归一化"
```

---

### Task 7: OCR 适配器与结果缓存

**Files:**
- Create: `backend/invoice/ocr.py`, `tests/test_ocr.py`

**Interfaces:**
- Produces:
  - `class OcrEngine(Protocol)`: `def recognize(self, image_path: Path) -> list[str]`
  - `class RapidOcrEngine`: 懒加载 `rapidocr_onnxruntime.RapidOCR`，返回按「行顺序」的文本列表（`result` 的 `txts`，或按 `[x, y]` 框排序）
  - `class CachedOcrEngine`: `__init__(self, engine: OcrEngine, cache_dir: Path)`；命中 `<cache_dir>/<image_stem>.txt` 直接读（每行一条），未命中则识别并写入

- [ ] **Step 1: 写失败测试**

```python
class FakeEngine:
    def __init__(self): self.calls = 0
    def recognize(self, image_path): self.calls += 1; return ["发票代码", "发票号码 123"]

def test_recognize_returns_lines_in_order():
    assert RapidOcrEngine  # 类存在
    assert OcrEngine  # Protocol 存在

def test_second_call_uses_cache(tmp_path):
    engine = FakeEngine()
    cached = CachedOcrEngine(engine, tmp_path / "cache")
    img = tmp_path / "inv.jpg"; img.write_bytes(b"x")
    assert cached.recognize(img) == ["发票代码", "发票号码 123"]
    assert cached.recognize(img) == ["发票代码", "发票号码 123"]
    assert engine.calls == 1
    assert (tmp_path / "cache" / "inv.txt").read_text(encoding="utf-8").splitlines() == ["发票代码", "发票号码 123"]

@pytest.mark.integration
def test_rapidocr_reads_real_image(tmp_path):
    # 需要 rapidocr 模型与一张真实发票；没有素材时 skip
    pytest.importorskip("rapidocr_onnxruntime")
    img = Path(os.environ["INVOICE_SAMPLE"])
    lines = RapidOcrEngine().recognize(img)
    assert any("发票" in line for line in lines)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_ocr.py -v -m "not integration"`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现 OCR**

`RapidOcrEngine.recognize`：`result, _ = RapidOCR()(str(image_path))`；`result` 为 `[[box, text, score], ...]`，按 `box[0][1]`（y）再按 x 排序后取 `text`；空结果返回 `[]`。构造 OCR 实例放 `__init__`（只在首次构造时加载模型）。`CachedOcrEngine` 空结果也写缓存文件（避免重复识别空白图）。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_ocr.py -v -m "not integration"`
Expected: PASS（2 passed，1 deselected）

- [ ] **Step 5: 提交**

```bash
git add backend/invoice/ocr.py tests/test_ocr.py
git commit -m "feat: OCR 适配器与按图片缓存"
```

---

### Task 8: 抽取（OCR 文本 → InvoiceRecord）

**Files:**
- Create: `backend/invoice/extract.py`, `tests/test_extract.py`

**Interfaces:**
- Consumes: Task 2 provider（只需 `.chat(messages, tools=None)`）；Task 6 `InvoiceRecord`、`FIELD_LABELS`。
- Produces:
  - `@dataclass class ExtractionResult`: `record: InvoiceRecord`, `error: str | None`, `raw_text: str`
  - `def build_extraction_prompt(ocr_text: str) -> str`
  - `def extract_invoice(ocr_text: str, provider: Any, max_retries: int = 1) -> ExtractionResult`

- [ ] **Step 1: 写失败测试**

```python
GOOD = '{"invoice_number": "12345678", "issue_date": "2026年1月5日", "total": "¥113.00"}'

def test_extract_parses_valid_json():
    p = ScriptedProvider([ChatReply("```json\n" + GOOD + "\n```", [], {})])
    res = extract_invoice("发票号码 12345678", p)
    assert res.error is None
    assert res.record.invoice_number == "12345678"
    assert res.record.issue_date == "2026-01-05"
    assert res.record.total == Decimal("113.00")

def test_extract_retries_once_on_invalid_json():
    p = ScriptedProvider([ChatReply("不是 JSON", [], {}), ChatReply(GOOD, [], {})])
    res = extract_invoice("发票号码 12345678", p)
    assert res.error is None and res.record.invoice_number == "12345678"
    assert p.calls == 2

def test_extract_returns_error_after_retries():
    # Review Focus 1：识别不出时必须给出明确 error，且所有字段为空
    p = ScriptedProvider([ChatReply("抱歉", [], {}), ChatReply("抱歉", [], {})])
    res = extract_invoice("随便一段文字", p)
    assert res.error is not None and "抽取失败" in res.error
    assert all(v is None for v in res.record.model_dump().values())

def test_extract_prompt_contains_field_labels_and_no_invention_rule():
    prompt = build_extraction_prompt("发票代码 044001900111")
    assert "发票号码" in prompt and "不得编造" in prompt
    assert "发票代码 044001900111" in prompt
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_extract.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现抽取**

- prompt：要求只输出 JSON 对象、键必须是 13 个英文字段之一、缺失填 `null`、**严禁编造**、附 `FIELD_LABELS` 说明与 OCR 原文。
- 解析：剥掉 ``` 代码块围栏后 `json.loads`；`InvoiceRecord(**data)`。
- 失败（JSON 非法或校验失败）且还有重试次数 → 把错误信息追加成一条 user 消息再请求；全部失败 → `ExtractionResult(InvoiceRecord(), f"抽取失败: {err}", ocr_text)`。
- `provider.chat(..., tools=None)`。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_extract.py -v`
Expected: PASS（4 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/invoice/extract.py tests/test_extract.py
git commit -m "feat: OCR 文本到 InvoiceRecord 的结构化抽取与重试"
```

---

### Task 9: 台账审计、映射、查重与追加

**Files:**
- Create: `backend/invoice/sheet.py`, `tests/test_sheet.py`
- Modify: `tests/conftest.py`（加 `_make_ledger` / `_default_mapping_file` 两个 helper）

**Interfaces:**
- Consumes: Task 6 `InvoiceRecord`。
- Produces:
  - `@dataclass class LedgerAudit`: `blocked_reasons: list[str]`, `warnings: list[str]`, 以及 `has_merged_cells/has_formulas/has_charts/has_images/has_pivot/has_macros/has_external_links/has_data_validation/has_conditional_formatting: bool`
  - `class LedgerError(Exception)`
  - `def audit_workbook(path: Path) -> LedgerAudit`
  - `def load_mapping(path: Path) -> dict[str, str]`
  - `def resolve_columns(headers: list[str], mapping: dict[str, str]) -> dict[str, int]`（0-based 索引）
  - `def find_existing(path: Path, mapping: dict[str, str], invoice_code: str | None, invoice_number: str | None, sheet_name: str = "") -> dict | None`
  - `@dataclass class AppendResult`: `status: Literal["written", "duplicate"]`, `row: int | None`, `message: str`
  - `def append_record(path: Path, mapping: dict[str, str], record: InvoiceRecord, backup_dir: Path, sheet_name: str = "") -> AppendResult`

- [ ] **Step 1: 写失败测试**

用 `openpyxl` 在 `tmp_path` 造台账（表头 `发票号码/发票代码/开票日期/销售方/金额(不含税)/税额/价税合计`）：

```python
def _make_ledger(path, rows=()):
    wb = Workbook(); ws = wb.active
    ws.append(["发票号码", "发票代码", "开票日期", "销售方", "金额(不含税)", "税额", "价税合计"])
    for r in rows: ws.append(r)
    wb.save(path)

def test_audit_reports_merged_cells_and_formulas_as_warnings(tmp_path):
    p = tmp_path / "l.xlsx"; _make_ledger(p)
    wb = load_workbook(p); ws = wb.active
    ws.merge_cells("A2:B2"); ws["C2"] = "=TODAY()"; wb.save(p)
    a = audit_workbook(p)
    assert a.has_merged_cells and a.has_formulas
    assert a.blocked_reasons == [] and a.warnings

def test_audit_blocks_on_charts(tmp_path):
    p = tmp_path / "l.xlsx"; _make_ledger(p)
    wb = load_workbook(p); ws = wb.active
    chart = BarChart(); chart.add_data(Reference(ws, min_col=5, min_row=1, max_row=2)); ws.add_chart(chart, "I2"); wb.save(p)
    a = audit_workbook(p)
    assert a.has_charts and any("图表" in r for r in a.blocked_reasons)

def test_load_mapping_rejects_unknown_field(tmp_path):
    p = tmp_path / "m.yaml"; p.write_text("invoice_number: 发票号码\nfoo: 列\n", encoding="utf-8")
    with pytest.raises(LedgerError, match="foo"):
        load_mapping(p)

def test_append_record_writes_only_mapped_columns_and_backs_up(tmp_path):
    ledger = tmp_path / "l.xlsx"; _make_ledger(ledger)
    backups = tmp_path / "bk"
    mapping = load_mapping(_default_mapping_file(tmp_path))
    rec = InvoiceRecord(invoice_number="123", invoice_code="044", seller_name="某公司",
                        amount_excl_tax="100", tax_amount="13", total="113", buyer_name="不该写入")
    res = append_record(ledger, mapping, rec, backups)
    assert res.status == "written" and res.row == 2
    ws = load_workbook(ledger).active
    assert [c.value for c in ws[2]] == ["123", "044", None, "某公司", 100, 13, 113]
    assert ws["C2"].value is None                      # 未映射的 issue_date 不写
    assert list(backups.glob("l-*.xlsx"))              # 备份存在

def test_append_record_rejects_duplicate(tmp_path):
    # Review Focus 2
    ledger = tmp_path / "l.xlsx"; _make_ledger(ledger, rows=[["123", "044", None, "某公司", 100, 13, 113]])
    res = append_record(ledger, mapping, InvoiceRecord(invoice_number="123", invoice_code="044"), tmp_path / "bk")
    assert res.status == "duplicate" and res.row == 2
    assert load_workbook(ledger).active.max_row == 2   # 没有新增行

def test_append_record_rejects_missing_invoice_number(tmp_path):
    # Review Focus 1
    with pytest.raises(LedgerError, match="发票号码"):
        append_record(ledger, mapping, InvoiceRecord(seller_name="某公司"), tmp_path / "bk")

def test_append_refuses_when_audit_blocked(tmp_path):
    # Review Focus 3：有图表就不写，原文件不变
    ledger = tmp_path / "l.xlsx"; _make_ledger(ledger)
    _add_bar_chart(ledger)                              # 复用 test_audit_blocks_on_charts 的构造
    with pytest.raises(LedgerError, match="图表|拒绝"):
        append_record(ledger, mapping, InvoiceRecord(invoice_number="9", invoice_code="0"), tmp_path / "bk")
    assert load_workbook(ledger).active["A1"].value == "发票号码"   # 表头未动
    assert load_workbook(ledger).active.max_row == 1

def test_duplicate_without_code_matches_number_only(tmp_path):
    # 全电发票无代码：("" , number) 与 (None, number) 视为同一张
    ledger = tmp_path / "l.xlsx"; _make_ledger(ledger, rows=[["123", None, None, "某公司", 100, 13, 113]])
    res = append_record(ledger, mapping, InvoiceRecord(invoice_number="123", invoice_code=None), tmp_path / "bk")
    assert res.status == "duplicate"
    assert load_workbook(ledger).active.max_row == 2
```

- conftest 里的 helper：`_make_ledger(path, rows)` 建 7 列表头 `["发票号码","发票代码","开票日期","销售方","金额(不含税)","税额","价税合计"]`；`_default_mapping_file(tmp_path)` 写一份映射 `invoice_number→发票号码, invoice_code→发票代码, issue_date→开票日期, seller_name→销售方, amount_excl_tax→金额(不含税), tax_amount→税额, total→价税合计` 并返回路径；`_add_bar_chart(path)` 构造一个 `BarChart` 加到 `I2` 后保存。

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_sheet.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现 sheet.py**

- `audit_workbook`：`load_workbook(path, keep_vba=path.suffix.lower()==".xlsm", data_only=False)`；检测 `ws.merged_cells.ranges`、`ws._charts`、`ws._images`、`wb._pivots`/`ws._pivots`、`path.suffix`、`ws.external_links`（`wb._external_links`）、`ws.data_validations`、`ws.conditional_formatting`、公式（遍历单元格 `isinstance(v, str) and v.startswith("=")`）。`blocked_reasons` 文案含「宏/图表/透视表/图片」与「请另存为纯数据副本」；`warnings` 列出合并区域与公式单元格坐标（最多列 5 个）。
- `load_mapping`：读 YAML（**不引入 PyYAML**——映射是 `键: 值` 两列表，手写解析即可；注释与空行跳过），键必须在 `InvoiceRecord.model_fields` 内，否则 `LedgerError`。
- `resolve_columns`：值匹配表头文本 → 索引；匹配单个列字母（如 `"E"`）→ `column_index_from_string - 1`；都匹配不上 → `LedgerError("列 'X' 不存在")`。
- `find_existing`：按 `(invoice_code or "", invoice_number or "")` 比较，返回 `{表头: 值}` 的第一条命中行；`invoice_number` 为空直接返回 `None`。
- `append_record`：`invoice_number` 空 → `LedgerError`；`audit_workbook` 有 `blocked_reasons` → `LedgerError`；重复 → `AppendResult("duplicate", row, "已存在：...")`；否则备份（`shutil.copy2` 到 `backups_dir / f"{stem}-{ts}.xlsx"`）→ `ws.append([...])`（未映射列填 `None`；`Decimal` 写 `float`）→ 保存 → `AppendResult("written", row, ...)`。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_sheet.py -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add backend/invoice/sheet.py tests/test_sheet.py
git commit -m "feat: 台账审计、列映射、查重与追加写入"
```

---

### Task 10: 四个发票工具接入注册表

**Files:**
- Create: `backend/invoice/tools.py`, `tests/test_invoice_tools.py`

**Interfaces:**
- Consumes: Task 3 `ToolRegistry`（`register/execute/execute_confirmed`）、Task 6/7/8/9、Task 1 `Settings`。
- Produces:
  - `@dataclass class ToolContext`: `settings: Settings`, `provider: Any`, `ocr: OcrEngine`, `sessions: SessionStore`
  - `class ParseInvoiceArgs(BaseModel)`: `image_id: str`
  - `class FindInvoiceArgs(BaseModel)`: `invoice_code: str | None = None`, `invoice_number: str`
  - `class ListArgs(BaseModel)`: `limit: int = 5`
  - `def build_registry(ctx: ToolContext) -> ToolRegistry`

工具名与行为：

| 名称 | 参数模型 | 行为 | 确认 |
|---|---|---|---|
| `parse_invoice` | `ParseInvoiceArgs` | 在 `uploads_dir` 用 `f"{image_id}.*"` 找图 → OCR（缓存）→ 抽取 → 返回 JSON `{"record": {...}, "ocr_text": "...", "error": ...}`；OCR 文本截断到 4000 字符 | 否 |
| `find_invoice` | `FindInvoiceArgs` | `find_existing` → 返回 `{"exists": true, "row": {...}}` 或 `{"exists": false}` | 否 |
| `list_recent_invoices` | `ListArgs` | 读台账最后 `limit` 行 → `{"rows": [...]}` | 否 |
| `append_invoice` | `InvoiceRecord`（作为参数模型） | 只在确认后执行：`append_record` → 返回 `{"status": "written"/"duplicate", "row", "message"}` | **是** |

- [ ] **Step 1: 写失败测试**

```python
def test_parse_invoice_returns_record_and_ocr_text(tmp_path):
    ctx, reg = _ctx(tmp_path, ocr_text="发票号码 12345678")
    out = json.loads(reg.execute("parse_invoice", '{"image_id": "img1"}').content)
    assert out["record"]["invoice_number"] == "12345678"
    assert "12345678" in out["ocr_text"]

def test_parse_invoice_unknown_image_reports_error(tmp_path):
    out = json.loads(reg.execute("parse_invoice", '{"image_id": "nope"}').content)
    assert out["error"] and "图片" in out["error"]

def test_append_invoice_requires_confirmation_and_writes_nothing(tmp_path):
    res = reg.execute("append_invoice", '{"invoice_number": "123", "invoice_code": "044"}', tool_call_id="c1")
    assert res.pending is not None
    assert load_workbook(ledger).active.max_row == 1      # 表头唯一

def test_execute_confirmed_writes_row(tmp_path):
    reg.execute("append_invoice", '{"invoice_number": "123", "invoice_code": "044"}', tool_call_id="c1")
    out = json.loads(reg.execute_confirmed("append_invoice",
        {"invoice_number": "123", "invoice_code": "044", "seller_name": "某公司"}).content)
    assert out["status"] == "written"
    assert load_workbook(ledger).active.max_row == 2

def test_duplicate_returns_duplicate_message(tmp_path):
    # Review Focus 2
    out = json.loads(reg.execute_confirmed("append_invoice", {"invoice_number": "123", "invoice_code": "044"}).content)
    assert out["status"] == "duplicate"

def test_find_invoice_and_list_recent(tmp_path):
    assert json.loads(reg.execute("find_invoice", '{"invoice_number": "123", "invoice_code": "044"}').content)["exists"] is True
    assert len(json.loads(reg.execute("list_recent_invoices", '{"limit": 3}').content)["rows"]) >= 1
```

`_ctx(tmp_path, ocr_text=...)` 是测试里的 helper：`tmp_path` 下建 `uploads_dir`（放一个 `img1.jpg` 假文件）、台账（`_make_ledger` + 预置一行 `["123","044",...]`）、映射文件；返回 `(ToolContext(settings=_settings(tmp_path, sheet_path=ledger, uploads_dir=uploads), provider=ScriptedProvider([ChatReply(json.dumps(GOOD), [], {})]), ocr=CachedOcrEngine(FakeEngine([ocr_text]), tmp_path/"cache"), sessions=SessionStore(tmp_path/"s")), build_registry(ctx))`。

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_invoice_tools.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现 `build_registry`**

- 工具函数内部把 `LedgerError` 转成 `json.dumps({"error": str(e)}, ensure_ascii=False)` 返回（不抛异常，让模型看到可读错误）。
- `append_invoice` 的 fn 先查重（`find_existing`）再 `append_record`，两者都通过即可；包装 `append_record` 的 `AppendResult`。
- 描述文案写清入参与返回，特别是「`append_invoice` 需要用户确认，返回 pending 时不要再重复调用」。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_invoice_tools.py -v`
Expected: PASS（6 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/invoice/tools.py tests/test_invoice_tools.py
git commit -m "feat: 发票四工具（解析/查重/最近记录/确认后写入）"
```

---

### Task 11: 台账审计 CLI

**Files:**
- Create: `scripts/__init__.py`, `scripts/inspect_sheet.py`, `tests/test_inspect_sheet.py`

**Interfaces:**
- Consumes: Task 9 `audit_workbook`、Task 1 `Settings`。
- Produces:
  - `def format_audit(path: Path, audit: LedgerAudit) -> str`
  - `def main(argv: list[str] | None = None) -> int`（0 = 可写；2 = 被拦）

- [ ] **Step 1: 写失败测试**

```python
def test_format_audit_lists_blocked_reasons_and_warnings(tmp_path, ledger_with_chart):
    text = format_audit(ledger_with_chart, audit_workbook(ledger_with_chart))
    assert "图表" in text and "拒绝" in text

def test_main_returns_2_when_blocked(ledger_with_chart):
    assert main(["--path", str(ledger_with_chart)]) == 2

def test_main_returns_0_for_plain_ledger(tmp_path):
    p = tmp_path / "l.xlsx"; _make_ledger(p)
    assert main(["--path", str(p)]) == 0
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_inspect_sheet.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现 CLI**

`argparse --path`（可省略，则用 `Settings.sheet_path`）；打印中文报告：文件、工作表、审计项逐条 ✅/⚠️/⛔、警告明细、结论（可写入 / 拒绝写入 + 原因 + 建议）。无 `--path` 且未配台账 → 打印指引并返回 1。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_inspect_sheet.py -v`
Expected: PASS（3 passed）

- [ ] **Step 5: 提交**

```bash
git add scripts/__init__.py scripts/inspect_sheet.py tests/test_inspect_sheet.py
git commit -m "feat: 台账写入前审计 CLI"
```

---

### Task 12: FastAPI 骨架（健康、设置、上传、会话）

**Files:**
- Create: `backend/main.py`, `tests/test_api.py`
- Modify: `backend/config.py`（如需暴露 `reload`）

**Interfaces:**
- Consumes: Task 1/2/5/10。
- Produces:
  - `def create_app(settings: Settings | None = None, provider: Any | None = None) -> FastAPI`
  - `app.state.settings` / `app.state.provider` / `app.state.registry` / `app.state.sessions` / `app.state.pending`（dict）
  - 路由：
    - `GET /api/health` → `{"status": "ok", "profile": "<name>"}`
    - `GET /api/settings` → `{"profile", "location", "model", "privacy_mode", "sheet_path", "profiles": [{"name","location","model"}]}`
    - `POST /api/settings/profile` body `{"profile": "ollama"}` → 写 `config.local.toml` 并重建 `app.state.provider`，返回 `GET /api/settings` 同结构
    - `POST /api/uploads` multipart `file` → `{"image_id": "<uuid hex>", "filename": "..."}`（存 `uploads_dir/<image_id><后缀>`）
    - `GET /api/sessions` → `{"sessions": [...]}`
    - `POST /api/sessions` body `{"title": ""}`（空则用时间）→ `{"session_id"}`
    - `GET /api/sessions/{session_id}/messages` → `{"messages": [...]}`
  - `if __name__ == "__main__": uvicorn.run("backend.main:app", host="127.0.0.1", port=8000)`

- [ ] **Step 1: 写失败测试**

`test_api.py` 顶部建 fixture：`_settings(tmp_path)` 写最小 `config.toml`（deepseek + ollama 两个 profile、`sheet.path` 指向 `tmp_path/"l.xlsx"`、`storage.*` 指向 `tmp_path/data/...`）后 `load_settings(tmp_path)`；`client` fixture 是 `TestClient(create_app(settings=_settings(tmp_path)))`。

```python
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

def test_create_and_list_sessions(client):
    sid = client.post("/api/sessions", json={"title": "12月发票"}).json()["session_id"]
    assert client.get("/api/sessions").json()["sessions"][0]["id"] == sid
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_api.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现 API 骨架**

- `create_app` 用 `lifespan` 或直接构造：`settings = settings or load_settings()`；`settings.check_privacy()` 抛 `ConfigError` → 启动直接失败并打印可读原因；`provider = provider or _build_provider(settings)`（`_build_provider` 构造 `OpenAICompatProvider(profile.base_url, settings.api_key(), profile.model)`）。
- 上传：后缀白名单 `{.jpg,.jpeg,.png,.bmp,.webp,.tif,.tiff}`，大小上限 20MB，读入后写盘。
- 设置切换：校验 profile 存在 → `write_local_overrides(root, {"active": {"profile": name}})` → 重新 `load_settings` 并 `check_privacy` → 重建 provider；失败返回 400 并保留原配置。
- `GET /api/sessions/{id}/messages` 的 `FileNotFoundError` → 404。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_api.py -v`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/main.py tests/test_api.py
git commit -m "feat: FastAPI 骨架（健康、设置切换、上传、会话接口）"
```

---

### Task 13: 聊天、确认闸门与 handoff 接口

**Files:**
- Modify: `backend/main.py`, `tests/test_api_chat.py`

**Interfaces:**
- Consumes: Task 4 `AgentLoop`、Task 3 `PendingAction`、Task 10 `build_registry`、Task 5 `SessionStore`。
- Produces:
  - `POST /api/sessions/{session_id}/chat` body `{"text": str, "image_id": str | None}` → `{"content": str | None, "pending": {"action_id","tool","preview"} | None}`
  - `POST /api/sessions/{session_id}/confirm` body `{"action_id": str, "record": {...}}` → `{"content": str, "written": bool}`
  - `POST /api/sessions/{session_id}/reject` body `{"action_id": str}` → `{"content": str}`
  - `POST /api/sessions/{session_id}/handoff` → `{"markdown": str, "path": str}`
  - `def build_handoff_markdown(messages: list[dict], provider: Any) -> str`

行为：
- `chat`：加载会话消息 → append `{"role":"user","content": text}`（有 `image_id` 时在文本前加 `（图片 image_id=...）`）→ `AgentLoop(provider, registry, max_turns=settings.max_turns).run(messages)` → 持久化新增消息 → 返回 `content` 与 `pending`（`pending.preview` 为 `pending.arguments`）。
- `confirm`：取 `pending = app.state.pending[action_id]` → `registry.execute_confirmed(tool, record if tool=="append_invoice" else pending.arguments)` → append `{"role":"tool","tool_call_id": pending.tool_call_id,"content": result.content}` → 再 `run` 一次拿最终回答 → 返回 `written = (json.loads(result.content)["status"] == "written")`。
- `reject`：append `{"role":"tool",...,"content":"用户已取消本次写入"}` → 再 `run`。
- `handoff`：`build_handoff_markdown` 把最近 40 条消息压缩成中文提示（目标/已完成/未决/下一步）交给 provider，取回复文本；`sessions.write_handoff` 落盘。

- [ ] **Step 1: 写失败测试**

```python
def test_chat_returns_text(tmp_path):
    app = create_app(settings=_settings(tmp_path), provider=ScriptedProvider([ChatReply("你好", [], {})]))
    client = TestClient(app)
    sid = client.post("/api/sessions", json={"title": "t"}).json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/chat", json={"text": "hi"})
    assert r.json()["content"] == "你好" and r.json()["pending"] is None
```

`test_api_chat.py` 的 fixture：`ledger`（`_make_ledger`）、`provider`（第 1 次返回 `append_invoice` 的 `ToolCall`，之后返回文本「已归档」的 `ScriptedProvider`）、`client` 用带 provider 的 `create_app`、`sid`（新建会话）、`action_id`（先调一次 chat 拿 `pending.action_id`）。

```python
def test_chat_returns_pending_card_for_append(client, ledger, sid):
    data = client.post(f"/api/sessions/{sid}/chat", json={"text": "归档这张"}).json()
    assert data["pending"]["tool"] == "append_invoice"
    assert data["pending"]["preview"]["invoice_number"] == "123"
    assert load_workbook(ledger).active.max_row == 1        # 未确认前不写入

def test_confirm_writes_row_and_resumes(client, ledger, action_id, sid):
    data = client.post(f"/api/sessions/{sid}/confirm",
                       json={"action_id": action_id, "record": {"invoice_number": "123", "invoice_code": "044"}}).json()
    assert data["written"] is True
    assert data["content"] == "已归档"
    assert load_workbook(ledger).active.max_row == 2

def test_reject_writes_nothing_and_resumes(client, ledger, action_id, sid):
    r = client.post(f"/api/sessions/{sid}/reject", json={"action_id": action_id})
    assert load_workbook(ledger).active.max_row == 1
    assert r.json()["content"] == "已归档"

def test_confirm_with_unknown_action_returns_404(client, sid):
    r = client.post(f"/api/sessions/{sid}/confirm", json={"action_id": "nope", "record": {}})
    assert r.status_code == 404

def test_handoff_returns_markdown_and_writes_file(client, sid, tmp_path):
    data = client.post(f"/api/sessions/{sid}/handoff").json()
    assert data["markdown"]
    assert (tmp_path / "data/sessions" / sid / "handoff.md").exists()

def test_chat_with_image_id_prefixes_message(client, sid):
    client.post(f"/api/sessions/{sid}/chat", json={"text": "归档", "image_id": "img1"})
    msgs = client.get(f"/api/sessions/{sid}/messages").json()["messages"]
    assert "image_id=img1" in msgs[-1]["content"]
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_api_chat.py -v`
Expected: FAIL（路由不存在）

- [ ] **Step 3: 实现聊天/确认/handoff 路由**

- `app.state.pending` 存 `PendingAction`（进程内 dict；重启丢失可接受，会话里已有 tool 消息作为痕迹）。
- 会话持久化只写新增消息：`before = len(messages)`，`run()` 后把 `messages[before:]` 逐条 append（包含 assistant 的 tool_calls 与 tool 消息）。
- 错误：未知 session → 404；`ToolError`/`LedgerError` 在 confirm 阶段被 `execute_confirmed` 包装成文本回填，不返回 500。
- handoff prompt 明确「只依据会话内容，不编造未发生的动作」。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_api_chat.py -v`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/main.py tests/test_api_chat.py
git commit -m "feat: 聊天、确认/放弃闸门与 handoff 接口"
```

---

### Task 14: Vue 前端与静态托管

**Files:**
- Create: `frontend/package.json`, `frontend/vite.config.js`, `frontend/index.html`, `frontend/src/main.js`, `frontend/src/api.js`, `frontend/src/App.vue`, `frontend/src/components/DropZone.vue`, `frontend/src/components/ChatPanel.vue`, `frontend/src/components/InvoiceConfirmCard.vue`, `frontend/src/components/SettingsPanel.vue`
- Modify: `backend/main.py`（挂载 `frontend/dist`）

**Interfaces:**
- Consumes: Task 12/13 的 HTTP 契约（见上）。
- Produces: `frontend/src/api.js` 导出 `getSettings, switchProfile, uploadImage, listSessions, createSession, getMessages, sendChat, confirmAction, rejectAction, generateHandoff`（全部 `fetch` + `JSON`，错误统一 `throw new Error(detail)`）。

- [ ] **Step 1: 初始化前端**

`package.json`：`vue ^3.5`，devDeps `vite ^5` + `@vitejs/plugin-vue ^5`；scripts `dev` / `build` / `preview`。`vite.config.js` 里 `server.proxy = { '/api': 'http://127.0.0.1:8000' }`。

- [ ] **Step 2: 实现组件**

- `App.vue`：三列布局（左会话列表 + 新建；中 `ChatPanel`；右 `DropZone` + `InvoiceConfirmCard` + `SettingsPanel`）；顶部显示当前 profile 与隐私模式。
- `DropZone.vue`：`dragover`/`drop` + `<input type="file" accept="image/*">`；上传成功 `emit('uploaded', {imageId, filename})`；上传中显示文件名，失败显示错误文本。
- `ChatPanel.vue`：`:messages`、`@send`；用户/助手气泡；`role === "tool"` 折叠显示（工具名 + 结果前 200 字）；`role === "assistant"` 且有 `tool_calls` 时显示「调用工具：parse_invoice」。
- `InvoiceConfirmCard.vue`：`props.pending`；把 `preview` 的 13 个字段用 `FIELD_LABELS` 中文标签渲染成可编辑表单（金额输入保留字符串再提交），`emit('confirm', editedRecord)` / `emit('reject')`。
- `SettingsPanel.vue`：profile 下拉（标注 cloud/local）、只读显示表格路径与隐私模式，切换后 `emit('profile-changed')`。

- [ ] **Step 3: 构建验证**

Run: `cd frontend && npm install && npm run build`
Expected: 退出码 0，生成 `frontend/dist/index.html`

- [ ] **Step 4: 后端托管构建产物**

`backend/main.py`：若 `Path(root/"frontend/dist/index.html")` 存在 → `app.mount("/", StaticFiles(directory=..., html=True), name="ui")`（放在所有 `/api` 路由之后注册）。

- [ ] **Step 5: 手工冒烟（记录结果）**

Run: `python -m backend.main`，浏览器打开 `http://127.0.0.1:8000`，逐项确认：
1. 顶部显示当前 profile；设置面板可切换。
2. 拖一张图片 → 缩略图/文件名出现，聊天里出现用户消息。
3. 助手触发 `append_invoice` → 出现确认卡片，字段可编辑。
4. 取消 → 无新行；再拖一次 → 确认 → 台账多一行。
5. 同一张再拖一次 → 卡片提示已存在，确认后仍不新增行。

- [ ] **Step 6: 提交**

```bash
git add frontend/package.json frontend/vite.config.js frontend/index.html frontend/src backend/main.py
git commit -m "feat: Vue 3 前端（拖拽、聊天、确认卡片、设置）与静态托管"
```

---

### Task 15: 评测指标与运行器

**Files:**
- Create: `backend/invoice/eval.py`, `scripts/run_eval.py`, `tests/test_eval.py`

**Interfaces:**
- Consumes: Task 6/7/8/10。
- Produces:
  - `def normalize_for_compare(value: Any) -> str`（金额→两位小数字符串、日期→`YYYY-MM-DD`、去空白/全角、`None`→`""`）
  - `def compare_record(expected: dict, actual: InvoiceRecord) -> dict[str, bool]`（只比较 `expected` 里非空字段）
  - `def ocr_recall(ocr_text: str, expected: dict) -> dict[str, bool]`（期望值归一化后是否出现在 OCR 文本中）
  - `@dataclass class EvalReport`: `profile: str`, `cases: int`, `field_accuracy: dict[str, float]`, `exact_match_rate: float`, `ocr_miss: dict[str, int]`
  - `def run_eval(cases: list[dict], provider: Any, ocr: OcrEngine, image_dir: Path) -> EvalReport`
  - `def format_report_markdown(report: EvalReport) -> str`
  - `scripts/run_eval.py`: `main(argv) -> int`，参数 `--cases`、`--images`、`--profiles a,b`、`--out`；结果写 `data/eval/reports/<profile>-<timestamp>.json` 并打印 Markdown。

- [ ] **Step 1: 写失败测试**

```python
def test_normalize_for_compare_unifies_amount_date_fullwidth():
    assert normalize_for_compare(Decimal("1234.5")) == "1234.50"
    assert normalize_for_compare("¥1,234.50") == "1234.50"
    assert normalize_for_compare("2026年1月5日") == "2026-01-05"
    assert normalize_for_compare(None) == ""

def test_compare_record_ignores_unlabelled_and_empty_expected_fields():
    exp = {"invoice_number": "123", "total": "113.00", "seller_name": None}
    actual = InvoiceRecord(invoice_number="123", total="113.0", seller_name="某公司")
    assert compare_record(exp, actual) == {"invoice_number": True, "total": True}

def test_ocr_recall_flags_value_lost_by_ocr():
    assert ocr_recall("发票号码 12345678", {"invoice_number": "12345678"}) == {"invoice_number": True}
    assert ocr_recall("发票号码 12 345678", {"invoice_number": "12345678"}) == {"invoice_number": True}  # 空白不计
    assert ocr_recall("发票号码 999", {"invoice_number": "12345678"}) == {"invoice_number": False}

def test_run_eval_counts_field_accuracy(tmp_path):
    # 2 张图，1 张正确 1 张号码错 -> accuracy 0.5
    (tmp_path / "a.jpg").write_bytes(b"x"); (tmp_path / "b.jpg").write_bytes(b"x")
    cases = [
        {"image": "a.jpg", "expected": {"invoice_number": "123"}},
        {"image": "b.jpg", "expected": {"invoice_number": "456"}},
    ]
    provider = ScriptedProvider([
        ChatReply('{"invoice_number": "123"}', [], {}),
        ChatReply('{"invoice_number": "999"}', [], {}),
    ])
    report = run_eval(cases, provider, FakeEngine(["发票号码 123"]), tmp_path)
    assert report.cases == 2
    assert report.field_accuracy["invoice_number"] == 0.5
    assert "invoice_number" in format_report_markdown(report)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_eval.py -v`
Expected: FAIL（模块不存在）

- [ ] **Step 3: 实现**

- `run_eval` 对每张图：`ocr.recognize(image_dir/case["image"])` → `extract_invoice` → `compare_record`；`ocr_recall` 单独统计。空 `expected` 的字段不进入分母。
- `format_report_markdown`：一张表（字段 / 准确率 / OCR 丢失次数）+ 总结行（`cases`、`exact_match_rate`）。
- 脚本里对每个 profile 重新 `load_settings`（用 `write_local_overrides` 临时切换不可行——改为直接构造 `OpenAICompatProvider` 用 profile 配置），输出后**恢复** `config.local.toml` 内容。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_eval.py -v`
Expected: PASS（4 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/invoice/eval.py scripts/run_eval.py tests/test_eval.py
git commit -m "feat: 评测指标（字段准确率 / OCR 召回）与运行器"
```

---

### Task 16: 学习文档与端到端验收

**Files:**
- Create/Modify: `README.md`, `docs/learning-notes.md`, `config/secrets.env.example`, `docs/smoke-checklist.md`

**Interfaces:** 无新代码接口。

- [ ] **Step 1: 写 README**

必须包含：项目用途、架构图（ASCII）、启动步骤（`python -m venv .venv` → `pip install -r requirements.txt` → `cd frontend && npm install && npm run build` → `python -m backend.main`）、首次配置四步（`config/config.toml` 填 `sheet.path` → `python -m scripts.inspect_sheet` 看审计结果 → 按表头填 `config/column_mapping.yaml` → `config/secrets.env` 填 API Key）、隐私模式说明、**跨机同步做法**（代码推私有 git 远程；`data/` 不进 git；`config.local.toml` 的 `storage.sessions_dir` 指向云盘同步文件夹或手动拷贝 `data/sessions/` 与评测素材）、常见错误（缺 Key、local_only 选云端、审计被拦）。

- [ ] **Step 2: 写学习笔记（每个技术的优势）**

`docs/learning-notes.md` 逐条写「它解决了什么 / 为什么这里选它 / 不选什么」：FastAPI、pydantic v2、OpenAI 兼容协议 + tool calling、手写 agent loop、Ollama、RapidOCR/ONNX Runtime、openpyxl、Vue 3 + Vite、JSONL 会话与 handoff、评测驱动；另附「后续可选：SSE 流式、LangGraph 对照、MCP 封装」各一句理由。

- [ ] **Step 3: 端到端验收（真实素材）**

准备：真实发票 ≥3 张、真实台账副本、真实云端 API Key。
逐项执行并记录在 `docs/smoke-checklist.md`：
1. `python -m scripts.inspect_sheet` → 审计结论与实际文件相符。
2. 拖 3 张发票 → 每张确认后台账各多一行，字段与图片人工核对一致。
3. 重复拖同一张 → 不新增行，卡片提示已存在。
4. 拖一张非发票图片（截图）→ 明确报「未识别到发票字段」，不新增行。
5. 切换 `ollama` profile（先 `ollama pull qwen2.5:7b`）→ 同一张发票再走一遍，记录与小模型的差异（工具调用是否稳、抽取质量）。
6. `python -m scripts.run_eval --profiles deepseek,ollama` → 产出对比报告。
7. 生成 handoff → 打开 `data/sessions/<id>/handoff.md`，确认可读、可直接交给另一个 agent。

- [ ] **Step 4: 提交**

```bash
git add README.md docs/learning-notes.md docs/smoke-checklist.md config/secrets.env.example
git commit -m "docs: README、技术学习笔记与端到端验收清单"
```

---

## 任务依赖顺序

1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 → 10 → 11 → 12 → 13 → 14 → 15 → 16

Task 6/7/8/9 之间无互相依赖（都只依赖 1/2 的接口），可由不同人并行；但 10 依赖 3+6+7+8+9，12 依赖 1+2+5+10，13 依赖 12，14 依赖 12+13。
