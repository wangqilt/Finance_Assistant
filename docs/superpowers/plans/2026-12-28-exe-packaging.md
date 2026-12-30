# Windows 便携 EXE 打包 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在已完成基础应用与手机上传增补后，把应用打包为不依赖目标机器 Python/Node 的 Windows 便携交付物（PyInstaller onedir 主交付，onefile 可选），配置/密钥/数据/台账全部外置，并完成干净环境验收。

**Architecture:** 新增 `backend/paths.py` 区分只读资源根（frozen 时 `_MEIPASS`，开发时项目根）与可写应用根（`FINANCE_ASSISTANT_HOME` 或 exe 同级目录），首次运行复制缺失的默认配置模板并创建 `data/`；新增 `exe_packaging/entry.py` 作为冻结入口（端口探测、自动开浏览器、启动 uvicorn）；用 `exe_packaging/FinanceAssistant.spec` + `scripts/build_exe.py` 收集前端构建产物、手机页、RapidOCR 模型/onnxruntime DLL 并输出 `release/FinanceAssistant/`；最终在无 Python/Node 的 Windows 环境验收。

**Tech Stack:** Python 3.11+、FastAPI + uvicorn、PyInstaller 6+（onedir，可选 onefile）、RapidOCR (onnxruntime)、Vue 3 + Vite（仅构建期需要 Node）、pytest。

**Spec:** `docs/superpowers/specs/2026-12-28-exe-packaging-design.md`；基础设计 `docs/superpowers/specs/2026-12-24-invoice-agent-design.md`；手机上传设计 `docs/superpowers/specs/2026-12-28-mobile-upload-design.md`

**前置条件：** 基础计划 Task 1–16 与手机上传增补计划 Task 1–8 已完成（现有测试全绿，手机页与收件箱可用）。

## Global Constraints

- 平台 Windows 10/11 x64；构建必须在 Windows 上进行；PyInstaller 仅构建机依赖；目标机器不得要求 Python/Node。
- 主交付 `release/FinanceAssistant/FinanceAssistant.exe`（onedir，`console=True`，`upx=False`）；`--onefile` 为可选构建参数，通过环境变量 `FINANCE_ONE_FILE=1` 切换。
- 只读资源根：frozen 时 `sys._MEIPASS`（onedir 为 `_internal`，onefile 为临时解压目录）；开发时项目根。可写应用根：`FINANCE_ASSISTANT_HOME` 优先，其次 frozen 时 `sys.executable` 所在目录，开发时项目根。
- 打包资源必须包含：`frontend/dist`、`backend/static/m.html`、`config/config.toml`、`config/column_mapping.yaml`、`config/secrets.env.example`、RapidOCR 模型/配置与 onnxruntime DLL、uvicorn 子模块。
- 首次运行在应用根创建 `config/`、`data/{uploads,inbox,sessions,backups,eval}`，并复制缺失的默认配置模板；绝不覆盖已有文件。
- 不得把 `config/secrets.env`、用户 `.xlsx`、`data/`、API Key 打进分发包。
- 端口默认 8000，占用时在 8000–8010 找空闲端口，实际端口用于浏览器 URL 与手机二维码/链接。
- frozen 模式自动打开 `http://127.0.0.1:<port>`；`--no-browser` 与 `FINANCE_ASSISTANT_NO_BROWSER=1` 可关闭；开发入口 `python -m backend.main` 行为不变。
- 手机上传的局域网中间件、token、Host/CSRF 校验、确认闸门、审计/备份/隐私模式保持原样。
- `build/`、`release/` 加入 `.gitignore`；`exe_packaging/FinanceAssistant.spec`、`requirements-build.txt` 进 git。
- 源码运行与现有 pytest 全部继续通过。

## Review Focus

1. **干净环境可运行**：没有 Python/Node 的 Windows 机器复制 `release/FinanceAssistant/` 后双击 exe 能启动、打开浏览器、加载前端与手机页；缺资源/缺模型/DLL 时有可读错误而不是黑屏静默退出。验证落到 Task 3 构建验证与 Task 4 净机验收。
2. **资源与用户数据分离**：frozen 时静态资源/模型来自 `_MEIPASS`，配置/数据只写应用根/`FINANCE_ASSISTANT_HOME`；重启后数据保留，移动 exe 目录仍工作；绝不写 `_MEIPASS`。测试落到 Task 1（路径/初始化）与 Task 4。
3. **首次运行不覆盖用户文件**：已存在的 `config.toml`/`column_mapping.yaml`/`secrets.env` 保留；缺失模板才复制；资源模板也缺失时启动报可读错误。测试落到 Task 1、Task 2、Task 4。
4. **端口冲突与启动体验**：8000 被占用时选下一个空闲端口，浏览器 URL 与手机二维码都使用实际端口；无可用端口返回 1 并打印中文错误；`--no-browser` 生效。测试落到 Task 2、Task 4。
5. **分发包不泄露敏感数据**：`release/` 内没有 `secrets.env`、用户台账、`data/`、API Key；分发前可检查。验证落到 Task 3/4。

---

### Task 1: 运行期路径抽象与首次运行初始化

**Files:**
- Create: `backend/paths.py`
- Modify: `backend/config.py`, `backend/main.py`
- Test: `tests/test_paths.py`

**Interfaces:**
- Consumes: 基础 Task 1 `load_settings(root)`、Task 12 `create_app`、Task 14 静态托管；手机上传计划 `m.html` 路由。
- Produces:
  - `def is_frozen() -> bool`
  - `def get_app_root() -> Path`
  - `def get_resource_root() -> Path`
  - `def resource_path(*parts: str) -> Path`
  - `def ensure_user_layout(root: Path | None = None) -> None`
  - `load_settings(root: Path | None = None)` 的默认根改为 `get_app_root()`
  - `create_app(settings=None, ...)` 未传 settings 时执行 `ensure_user_layout(root)` 后再 `load_settings(root)`

- [ ] **Step 1: 写失败测试**

`tests/test_paths.py`：

```python
def test_app_root_dev_defaults_to_repo(monkeypatch):
    monkeypatch.delenv("FINANCE_ASSISTANT_HOME", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert get_app_root() == Path(__file__).resolve().parents[1]

def test_app_root_prefers_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("FINANCE_ASSISTANT_HOME", str(tmp_path / "home"))
    assert get_app_root() == (tmp_path / "home").resolve()

def test_app_root_frozen_uses_executable_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("FINANCE_ASSISTANT_HOME", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "FinanceAssistant.exe"))
    assert get_app_root() == tmp_path

def test_resource_path_uses_meipass_when_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "mei"), raising=False)
    assert resource_path("backend", "static", "m.html") == tmp_path / "mei" / "backend" / "static" / "m.html"

def test_ensure_user_layout_seeds_missing_and_keeps_existing(tmp_path, monkeypatch):
    res = tmp_path / "res"
    (res / "config").mkdir(parents=True)
    (res / "config/config.toml").write_text("base", encoding="utf-8")
    (res / "config/column_mapping.yaml").write_text("invoice_number: 发票号码\n", encoding="utf-8")
    (res / "config/secrets.env.example").write_text("DEEPSEEK_API_KEY=\n", encoding="utf-8")
    monkeypatch.setattr("backend.paths.get_resource_root", lambda: res)
    root = tmp_path / "home"
    (root / "config").mkdir(parents=True)
    (root / "config/config.toml").write_text("mine", encoding="utf-8")
    ensure_user_layout(root)
    assert (root / "config/config.toml").read_text(encoding="utf-8") == "mine"
    assert (root / "config/column_mapping.yaml").read_text(encoding="utf-8") == "invoice_number: 发票号码\n"
    assert (root / "config/secrets.env.example").exists()
    for d in ["uploads", "inbox", "sessions", "backups", "eval"]:
        assert (root / "data" / d).is_dir()

def test_load_settings_default_root_uses_app_root(tmp_path, monkeypatch):
    _write_config(tmp_path)  # 用基础 tests/test_config.py 的最小配置写法
    monkeypatch.setattr("backend.config.get_app_root", lambda: tmp_path)
    assert load_settings().root == tmp_path
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_paths.py -v`
Expected: FAIL（`backend.paths` 不存在）

- [ ] **Step 3: 实现 `backend/paths.py` 并改默认根/静态资源路径**

- `backend/paths.py`：按 Interfaces 实现；`get_app_root()` 对 `FINANCE_ASSISTANT_HOME` 做 `expanduser().resolve()`；模块级项目根 `PROJECT_ROOT = Path(__file__).resolve().parents[1]`。
- `ensure_user_layout`：`root = root or get_app_root()`；创建 `root/"config"` 与 `root/"data"/d`（`d` 为 `uploads,inbox,sessions,backups,eval`）；对 `config/config.toml`、`config/column_mapping.yaml`、`config/secrets.env.example`，若目标不存在且 `resource_path("config", name)` 存在则 `shutil.copy2`；资源模板缺失时跳过。
- `backend/config.py`：`from backend.paths import get_app_root`，`load_settings(root=None)` 里 `root = Path(root) if root is not None else get_app_root()`；其余合并/解析逻辑不变。
- `backend/main.py`：
  - `create_app` 中 `settings is None` 分支：`root = get_app_root(); ensure_user_layout(root); settings = load_settings(root)`（注意基础测试传 `settings=` 时不触发模板复制）。
  - 所有静态资源路径改用 `resource_path`：手机页 `resource_path("backend", "static", "m.html")`；前端托管检查/挂载 `resource_path("frontend", "dist")` 与 `resource_path("frontend", "dist", "index.html")`。不要依赖 `Path.cwd()`。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_paths.py -v`
Expected: PASS（6 passed）

- [ ] **Step 5: 提交**

```bash
git add backend/paths.py backend/config.py backend/main.py tests/test_paths.py
git commit -m "feat: 运行期资源/数据路径抽象与首次运行初始化"
```

---

### Task 2: 冻结入口与启动行为

**Files:**
- Create: `exe_packaging/__init__.py`, `exe_packaging/entry.py`
- Test: `tests/test_entry.py`

**Interfaces:**
- Consumes: Task 1 `get_app_root`/`ensure_user_layout`/`load_settings`/`create_app`；基础 `Settings`。
- Produces:
  - `find_free_port(host: str, preferred: int, attempts: int = 11) -> int | None`
  - `browser_url(port: int) -> str`
  - `should_open_browser(no_browser: bool, frozen: bool) -> bool`
  - `open_browser_when_ready(url: str, delay: float = 1.5) -> threading.Timer`
  - `main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: 写失败测试**

`tests/test_entry.py`：

```python
def test_find_free_port_returns_preferred_or_none_when_busy():
    s = socket.socket()
    s.bind(("127.0.0.1", 0)); s.listen(1)
    port = s.getsockname()[1]
    try:
        assert find_free_port("127.0.0.1", port, attempts=1) is None
        assert find_free_port("127.0.0.1", port, attempts=3) != port
    finally:
        s.close()

def test_browser_url_and_should_open_browser(monkeypatch):
    assert browser_url(8123) == "http://127.0.0.1:8123"
    monkeypatch.delenv("FINANCE_ASSISTANT_NO_BROWSER", raising=False)
    assert should_open_browser(False, True) is True
    assert should_open_browser(True, True) is False
    assert should_open_browser(False, False) is False
    monkeypatch.setenv("FINANCE_ASSISTANT_NO_BROWSER", "1")
    assert should_open_browser(False, True) is False

def test_open_browser_when_ready_calls_webbrowser(monkeypatch):
    seen = []
    monkeypatch.setattr("exe_packaging.entry.webbrowser.open", lambda url: seen.append(url))
    timer = open_browser_when_ready("http://127.0.0.1:8123", delay=0.01)
    timer.join(timeout=1)
    assert seen == ["http://127.0.0.1:8123"]

def test_main_uses_free_port_and_opens_browser(monkeypatch, tmp_path):
    monkeypatch.setattr("exe_packaging.entry.get_app_root", lambda: tmp_path)
    monkeypatch.setattr("exe_packaging.entry.ensure_user_layout", lambda root: None)
    class S:
        mobile_enabled = True; mobile_host = "0.0.0.0"; mobile_port = 8000
        def model_copy(self, *, update):
            self.mobile_port = update["mobile_port"]; return self
    settings = S()
    captured = {}
    monkeypatch.setattr("exe_packaging.entry.load_settings", lambda root: settings)
    monkeypatch.setattr("exe_packaging.entry.find_free_port", lambda host, port: 8123)
    monkeypatch.setattr("exe_packaging.entry.create_app", lambda s: captured.setdefault("app", object()))
    monkeypatch.setattr("exe_packaging.entry.should_open_browser", lambda *a, **k: True)
    monkeypatch.setattr("exe_packaging.entry.open_browser_when_ready", lambda url: captured.setdefault("url", url))
    monkeypatch.setattr("exe_packaging.entry.uvicorn.run", lambda app, host, port, log_level="info": captured.update(host=host, port=port))
    assert main([]) == 0
    assert captured["url"] == "http://127.0.0.1:8123"
    assert captured["host"] == "0.0.0.0" and captured["port"] == 8123
    assert settings.mobile_port == 8123

def test_main_returns_1_when_no_port(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("exe_packaging.entry.get_app_root", lambda: tmp_path)
    monkeypatch.setattr("exe_packaging.entry.ensure_user_layout", lambda root: None)
    class S:
        mobile_enabled = False; mobile_host = "127.0.0.1"; mobile_port = 8000
        def model_copy(self, *, update): return self
    monkeypatch.setattr("exe_packaging.entry.load_settings", lambda root: S())
    monkeypatch.setattr("exe_packaging.entry.find_free_port", lambda host, port: None)
    assert main([]) == 1
    assert "端口" in capsys.readouterr().err or "端口" in capsys.readouterr().out
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_entry.py -v`
Expected: FAIL（`exe_packaging.entry` 不存在）

- [ ] **Step 3: 实现 `exe_packaging/entry.py`**

- `find_free_port`：对 `preferred .. preferred+attempts-1` 每个端口创建 `socket.socket(AF_INET, SOCK_STREAM)`，`bind((host, port))` 成功即关闭并返回；`OSError` 继续；全失败 `None`。
- `browser_url`、`should_open_browser`、`open_browser_when_ready` 按 Interfaces；`should_open_browser` 还要检查环境变量 `FINANCE_ASSISTANT_NO_BROWSER`（非空视为关闭）。
- `main(argv=None)`：`argparse.ArgumentParser(prog="FinanceAssistant")` 加 `--no-browser` 标志；执行 Task 1 初始化；按 `settings.mobile_enabled` 选 host；`port = find_free_port(host, settings.mobile_port)`；`None` 时 `print("没有可用端口（8000–8010），请关闭占用端口的程序后重试", file=sys.stderr)` 并返回 1；`settings = settings.model_copy(update={"mobile_port": port})`；`app = create_app(settings)`；若 `should_open_browser(args.no_browser, is_frozen())` 则 `open_browser_when_ready(browser_url(port))`；`uvicorn.run(app, host=host, port=port, log_level="info")`；返回 0。捕获启动异常打印可读错误返回 1（不要吞掉 traceback 到日志之外；控制台保留 `traceback.print_exc()`）。
- 文件末尾 `if __name__ == "__main__": raise SystemExit(main())`。

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_entry.py -v`
Expected: PASS（5 passed）

- [ ] **Step 5: 提交**

```bash
git add exe_packaging/__init__.py exe_packaging/entry.py tests/test_entry.py
git commit -m "feat: 冻结入口（空闲端口探测、自动开浏览器、启动 uvicorn）"
```

---

### Task 3: PyInstaller 配置与构建脚本

**Files:**
- Create: `requirements-build.txt`, `exe_packaging/FinanceAssistant.spec`, `scripts/build_exe.py`
- Modify: `.gitignore`
- Test: `tests/test_build_exe.py`

**Interfaces:**
- Consumes: Task 1 `resource_path` 资源布局、Task 2 `exe_packaging/entry.py`、基础计划的前端构建与模块。
- Produces:
  - `scripts/build_exe.py`: `missing_prereqs(root: Path) -> list[str]`、`build_command(python: str, spec: Path, distpath: Path, workpath: Path) -> list[str]`、`main(argv: list[str] | None = None) -> int`
  - 构建命令 `python -m scripts.build_exe [--onefile]`

- [ ] **Step 1: 写失败测试**

`tests/test_build_exe.py`：

```python
def test_missing_prereqs_reports_missing_frontend(tmp_path):
    errs = missing_prereqs(tmp_path)
    assert any("frontend/dist" in e for e in errs)
    assert any("config.toml" in e for e in errs)
    assert any("m.html" in e for e in errs)

def test_missing_prereqs_empty_when_all_present(tmp_path):
    for rel in ["frontend/dist/index.html", "backend/static/m.html",
                "config/config.toml", "config/column_mapping.yaml", "config/secrets.env.example"]:
        p = tmp_path / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text("x", encoding="utf-8")
    assert missing_prereqs(tmp_path) == []

def test_build_command_shape(tmp_path):
    cmd = build_command(sys.executable, tmp_path / "FinanceAssistant.spec", tmp_path / "release", tmp_path / "build")
    assert cmd[:3] == [sys.executable, "-m", "PyInstaller"]
    assert "--distpath" in cmd and str(tmp_path / "release") in cmd
    assert "--workpath" in cmd and str(tmp_path / "build") in cmd
    assert str(tmp_path / "FinanceAssistant.spec") in cmd
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_build_exe.py -v`
Expected: FAIL（`scripts.build_exe` 不存在）

- [ ] **Step 3: 实现打包配置与脚本**

- `requirements-build.txt`：

```
-r requirements.txt
pyinstaller>=6
```

- `scripts/build_exe.py`：
  - `PREREQS` 列表对应 5 个文件（相对 root）；`missing_prereqs` 返回 `f"缺少 {rel}"` 列表。
  - `build_command` 返回 `[python, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(distpath), "--workpath", str(workpath), str(spec)]`。
  - `main(argv=None)`：`--onefile` 标志；root 为仓库根（`Path(__file__).resolve().parents[1]`）；缺失前置项打印到 stderr 返回 1；`env = os.environ.copy()`，若 onefile 设 `env["FINANCE_ONE_FILE"] = "1"`；`subprocess.run(cmd, cwd=root, env=env)`；返回码非 0 返回该码；成功打印 onedir `release/FinanceAssistant/FinanceAssistant.exe` 或 onefile `release/FinanceAssistant.exe`；返回 0。
- `exe_packaging/FinanceAssistant.spec`：
  - `ROOT = Path(SPECPATH).resolve().parent`（`SPECPATH` 在 PyInstaller 中是 spec 所在目录）；`ONE_FILE = os.environ.get("FINANCE_ONE_FILE") == "1"`。
  - `datas`：`frontend/dist` → `frontend/dist`、`backend/static` → `backend/static`、`config/config.toml`/`config/column_mapping.yaml`/`config/secrets.env.example` → `config`；再 `extend(collect_all("rapidocr_onnxruntime"))` 的数据/二进制/隐藏导入；`binaries.extend(collect_dynamic_libs("onnxruntime"))`。
  - `hiddenimports` 加上 `collect_submodules("uvicorn")`。
  - `Analysis([str(ROOT / "packaging" / "entry.py")], pathex=[str(ROOT)], datas=datas, binaries=binaries, hiddenimports=hiddenimports, ...)`。
  - `EXE(pyz, a.scripts, [], exclude_binaries=True, name="FinanceAssistant", console=True, upx=False)`；onedir 用 `COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="FinanceAssistant")`；onefile 把 `a.binaries, a.datas` 传进 `EXE` 且不生成 `COLLECT`（`exclude_binaries=False`）。两种模式都输出到 `--distpath`。
  - 若首次打包运行时报缺模块/DLL，按报错把对应模块加入 `hiddenimports`/`binaries` 并重新在干净环境验证（不要只在本机“凑巧有环境”通过）。
- `.gitignore` 追加 `build/`、`release/`。

- [ ] **Step 4: 跑单测确认通过**

Run: `python -m pytest tests/test_build_exe.py -v`
Expected: PASS（3 passed）

- [ ] **Step 5: 执行真实构建验证**

Run（在仓库根，Windows，已装 Python 与 Node）：

```bash
pip install -r requirements-build.txt
cd frontend && npm install && npm run build && cd ..
python -m scripts.build_exe
```

Expected: 退出码 0；`release/FinanceAssistant/FinanceAssistant.exe` 与 `release/FinanceAssistant/_internal/` 存在；`_internal/frontend/dist/index.html`、`_internal/backend/static/m.html`、RapidOCR 模型文件均存在。可选再跑：

```bash
python -m scripts.build_exe --onefile
```

Expected: `release/FinanceAssistant.exe` 生成（记录体积与启动耗时；若因环境耗时过长可标注为可选验证）。

- [ ] **Step 6: 提交**

```bash
git add requirements-build.txt exe_packaging/FinanceAssistant.spec scripts/build_exe.py tests/test_build_exe.py .gitignore
git commit -m "build: PyInstaller onedir/onefile 打包配置与构建脚本"
```

---

### Task 4: 干净环境验收与文档

**Files:**
- Modify: `README.md`, `docs/learning-notes.md`, `docs/smoke-checklist.md`

**Interfaces:** 无新代码接口。

- [ ] **Step 1: 更新 README**

增加「打包为 Windows 便携 EXE」一节：前置（Windows、Python 构建机、Node 仅构建期、`pip install -r requirements-build.txt`、前端构建）、构建命令（onedir 与可选 onefile）、交付物布局（exe + `_internal` + exe 同级 `config/`/`data/`）、首次运行配置初始化与 `FINANCE_ASSISTANT_HOME` 重定向、端口自动选择/`--no-browser`、防火墙放行 exe、SmartScreen 未签名提示、隐私与数据外置说明、如何升级（替换 exe/`_internal`，保留外部 `config/`/`data/`）。

- [ ] **Step 2: 更新学习笔记**

在 `docs/learning-notes.md` 增加「打包与发布」：PyInstaller onedir vs onefile vs Nuitka（各自解决了什么/取舍/为什么选 onedir）、`sys.frozen`/`_MEIPASS`、资源根与可写根分离、`collect_all`/`collect_dynamic_libs`/隐藏导入、Q：为什么不把配置/密钥/数据打包进去；各写清楚。

- [ ] **Step 3: 净机验收并记录**

在 `docs/smoke-checklist.md` 追加打包验收项，并把结果记录在文件里：

1. 在未安装 Python/Node 的干净 Windows 环境（VM 或另一台电脑）复制 `release/FinanceAssistant/`，双击 exe，控制台显示监听、浏览器自动打开。
2. 首次运行在 exe 同级生成 `config/`（含默认 `config.toml`、`column_mapping.yaml`、`secrets.env.example`）与 `data/` 各子目录；修改 `config.toml` 后重启不被覆盖。
3. 配置 `sheet.path`、`column_mapping.yaml`、`secrets.env` 后，拖拽一张发票 → 确认 → 台账新增一行、备份生成。
4. 手机上传：二维码使用实际端口，手机同 Wi-Fi 扫码上传 → 桌面收件箱确认写入；防火墙允许 `FinanceAssistant.exe` 后正常访问。
5. 重启 EXE 后 `data/` 内容仍在；把整个目录移到另一路径仍可启动；设置 `FINANCE_ASSISTANT_HOME` 指向其他目录时配置/数据落在该目录。
6. `--onefile` 构建（如执行）通过 1–5，记录启动耗时与体积。
7. 检查 `release/` 内没有 `secrets.env`、`*.xlsx`、`data/`、API Key；`pytest` 全绿且 `python -m backend.main` 仍可运行。

- [ ] **Step 4: 提交**

```bash
git add README.md docs/learning-notes.md docs/smoke-checklist.md
git commit -m "docs: Windows 便携 EXE 打包说明、学习笔记与净机验收"
```

---

## 任务依赖顺序

Task 1 → Task 2 → Task 3 → Task 4。

前置：基础计划 Task 1–16、手机上传增补计划 Task 1–8 已完成。Task 1 改路径基础，Task 2 依赖 Task 1，Task 3 依赖 Task 1/2 与前端构建，Task 4 依赖 Task 3 的构建产物。
