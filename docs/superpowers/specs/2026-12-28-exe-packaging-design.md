# Windows 便携 EXE 打包设计（财务小助手 Agent 增补）

- 日期：2026-12-28
- 状态：已批准（用户要求作为独立里程碑 M6 加入）
- 关系：基础设计见 `2026-12-24-invoice-agent-design.md`，手机上传见 `2026-12-28-mobile-upload-design.md`；本文件只描述「把应用打包为不依赖本机 Python/Node 环境的 Windows 可执行交付物」这一独立里程碑
- 适用平台：Windows 10/11

## 1. 意图与为什么

现在应用以源码方式运行：需要本机安装 Python 3.11+、`pip install -r requirements.txt`，并先用 Node 构建 `frontend/dist`。这对开发和学习合适，但长期使用时希望有一个「复制到另一台 Windows 电脑、双击就能跑」的交付物，不需要在那台电脑上安装 Python、Node 或任何网盘/微信客户端。

打包不改变应用的运行逻辑：仍然是本地 FastAPI + 浏览器界面 + 本地 OCR/模型调用，手机拍照上传继续通过局域网访问同一个进程。

## 2. 目标

1. 提供构建脚本，在 Windows 上产出一个**便携目录** `release/FinanceAssistant/`，内含 `FinanceAssistant.exe` 及运行依赖；目标机器无需 Python/Node。
2. 可选 `--onefile` 产出单个 `FinanceAssistant.exe`（体验与 onedir 相同，仅启动稍慢、体积和杀毒误报风险更高）。
3. EXE 首次运行在可写应用目录（默认与 exe 同级，可用 `FINANCE_ASSISTANT_HOME` 重定向）创建 `config/`、`data/`，并复制缺失的默认配置模板；不覆盖用户已有配置。
4. 打包资源（`frontend/dist`、手机页 `backend/static/m.html`、RapidOCR 的 ONNX 模型与配置、onnxruntime 动态库）来自只读资源目录；用户配置、密钥、台账、数据只存在外部可写目录。
5. 在没安装 Python/Node 的干净 Windows 机器上完成端到端验收：启动、拖拽识别归档、手机扫码上传、确认写入、重启数据保留。

## 3. 非目标

- 不提供 MSI/安装器、自动更新、代码签名、应用商店发布（后续可选）。
- 不替换源码开发运行方式；`python -m backend.main`、测试、`scripts/inspect_sheet.py`、`scripts/run_eval.py` 仍从源码运行（v1 EXE 不打包 CLI 子命令）。
- 不追求完全隐藏控制台窗口；v1 保留控制台显示日志便于排错，无窗口/托盘模式列为后续改进。
- 不支持 Linux/macOS 跨平台打包。
- 不把 `config/secrets.env`、用户台账、`data/` 或 API Key 打进 EXE/资源目录。
- 不改变现有安全设计：局域网中间件、token、确认闸门、审计/备份、隐私模式均保持。

## 4. 反目标（技术上能做出来也算失败）

- 目标机器仍需安装 Python 或 Node 才能运行。
- 应用把配置/数据写到 PyInstaller 临时解压目录 `_MEIPASS`，重启后丢失或无法修改。
- 首次运行覆盖用户已经改过的 `config.toml` / `column_mapping.yaml` / `secrets.env`。
- 把用户 API Key、台账路径或真实发票打进分发包。
- 只在开发机（装有 Python/Node）上试运行成功，未在干净环境验证资源/模型/DLL 是否缺失。

## 5. 约束

- 构建必须在 Windows 上、目标同架构（x64）；PyInstaller 交叉编译不可靠。
- 使用 **PyInstaller `--onedir`** 作为主交付；`--onefile` 为可选构建参数。Python 3.11+。
- 只读资源根：冻结时 `sys._MEIPASS`（onedir 即 `_internal` 目录；onefile 即临时解压目录）；开发时项目根目录。
- 可写应用根：环境变量 `FINANCE_ASSISTANT_HOME` 优先，否则冻结时为 `sys.executable` 所在目录，开发时为项目根目录。
- `config/column_mapping.yaml` 与 `config/config.toml` 作为模板随资源打包；首次运行复制到应用根 `config/`；`config/secrets.env.example` 同。
- 端口默认 8000；若占用，在 8000–8010 找下一个可用端口，并以实际端口生成浏览器 URL 与手机二维码。
- 前端构建产物必须先存在（`frontend/dist/index.html`），打包脚本做前置检查并给出可读错误。
- `console=True`（v1）；未签名 exe 可能有 SmartScreen 提示，文档需说明。
- 源码运行与现有测试不回归；`build/`、`release/` 不进 git。

## 6. 方案选择

| 路线 | 做法 | 取舍 | 结论 |
|---|---|---|---|
| PyInstaller onedir | 目录内 exe + 依赖/资源；启动快、模型文件可靠 | 体积较大、目录多文件；需处理隐藏导入与数据文件 | **选中（主交付）** |
| PyInstaller onefile | 单 exe，启动时解压到临时目录 | 启动慢、临时目录写入、杀毒误报更高 | 可选构建目标 |
| Nuitka standalone | 编译为 C，启动快、源码保护 | 构建链更重、迭代慢，对学习/排错成本高 | 备选，写入学习笔记对照 |
| 嵌入 Python + 启动 bat/exe 手工拼装 | 最透明 | 依赖收集靠脚本，易漏库/版本不一致 | 排除 |

## 7. 设计

### 7.1 交付物布局

```
release/FinanceAssistant/            # 整个目录可压缩分发
├─ FinanceAssistant.exe
├─ _internal/                        # PyInstaller onedir 运行库与只读资源
│  ├─ frontend/dist/...
│  ├─ backend/static/m.html
│  ├─ config/                        # 默认模板（config.toml / column_mapping.yaml / secrets.env.example）
│  └─ rapidocr_onnxruntime/...       # ONNX 模型与配置
├─ config/                           # 首次运行自动初始化（用户可编辑）
│  ├─ config.toml
│  ├─ column_mapping.yaml
│  ├─ secrets.env.example
│  └─ config.local.toml              # 可选
└─ data/                             # 首次运行自动创建
   ├─ uploads/ inbox/ sessions/ backups/ eval/
```

开发时 `config/`、`data/`、`frontend/dist`、`backend/static/m.html` 都在项目根；打包后资源在 `_internal`，用户目录在 exe 同级。

### 7.2 路径模型

新增 `backend/paths.py`，统一所有路径决策：

- `is_frozen() -> bool`：`getattr(sys, "frozen", False)`。
- `get_app_root() -> Path`：
  1. 若设置 `FINANCE_ASSISTANT_HOME`，用其展开后的绝对路径；
  2. 否则若 frozen，用 `Path(sys.executable).resolve().parent`；
  3. 否则用项目根（`backend/` 的上一级）。
- `get_resource_root() -> Path`：frozen 用 `Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))`；否则项目根。
- `resource_path(*parts: str) -> Path`：`get_resource_root().joinpath(*parts)`。
- `ensure_user_layout(root: Path | None = None) -> None`：创建 `config/` 与 `data/{uploads,inbox,sessions,backups,eval}`；对缺失的 `config/config.toml`、`config/column_mapping.yaml`、`config/secrets.env.example` 从 `resource_path("config", name)` 复制；已存在文件绝不覆盖。若资源里没有模板（开发/测试）则跳过，不报错。
- `load_settings(root: Path | None = None)`：`root` 为空时取 `get_app_root()`。
- `create_app(settings=None, ...)`: 若未传 `settings`，先 `root = get_app_root()` → `ensure_user_layout(root)` → `load_settings(root)`。

资源路径替换：`backend/main.py` 中前端构建产物、手机页 `m.html` 一律通过 `resource_path(...)` 读取；不依赖当前工作目录。

### 7.3 入口与启动行为

- 新增 `exe_packaging/entry.py`：
  - `find_free_port(host: str, preferred: int, attempts: int = 11) -> int | None`：在 `preferred..preferred+attempts-1` 依次尝试 bind；成功返回端口，全失败返回 `None`。
  - `browser_url(port: int) -> str`：始终 `http://127.0.0.1:<port>`（即使服务绑定 `0.0.0.0`）。
  - `should_open_browser(no_browser: bool, frozen: bool) -> bool`：frozen 且未传 `--no-browser` 且环境变量 `FINANCE_ASSISTANT_NO_BROWSER` 未设置时自动开浏览器；开发运行不自动弹。
  - `open_browser_when_ready(url: str, delay: float = 1.5) -> threading.Timer`：延迟 `webbrowser.open(url)`。
  - `main(argv=None) -> int`：`root = get_app_root()` → `ensure_user_layout(root)` → `settings = load_settings(root)`；按 `mobile.enabled` 决定 host（启用 `settings.mobile_host`，否则 `127.0.0.1`）；`port = find_free_port(host, settings.mobile_port)`，无可用端口打印可读错误并返回 1；`settings = settings.model_copy(update={"mobile_port": port})`（二维码/链接使用实际端口）；`app = create_app(settings)`；必要时启动浏览器定时器；`uvicorn.run(app, host=host, port=port, log_level="info")`。
  - `if __name__ == "__main__": raise SystemExit(main())`。
- 控制台保留并输出 uvicorn 日志；启动失败/端口耗尽打印中文原因。
- 开发入口 `python -m backend.main` 保持原有行为（不自动弹浏览器、默认 localhost）。
- 自动浏览器定时器使用 daemon `threading.Timer`；`--no-browser` 与 `FINANCE_ASSISTANT_NO_BROWSER=1` 可关闭（测试/自动化用）。

### 7.4 PyInstaller 配置与构建脚本

- `requirements-build.txt`：`-r requirements.txt` + `pyinstaller>=6`（仅构建机需要）。
- `exe_packaging/FinanceAssistant.spec`：
  - 入口 `exe_packaging/entry.py`，`pathex` 指向项目根。
  - `datas` 包含：`frontend/dist` → `frontend/dist`、`backend/static` → `backend/static`、`config/config.toml`、`config/column_mapping.yaml`、`config/secrets.env.example` → `config`。
  - `collect_all("rapidocr_onnxruntime")` 收集模型/配置/子模块；`collect_dynamic_libs("onnxruntime")` 收集 DLL；`hiddenimports` 至少包含 `uvicorn` 子模块（`collect_submodules("uvicorn")`）以及运行时报缺失时补充的模块。
  - `console=True`、`upx=False`、`name="FinanceAssistant"`。
  - 通过环境变量 `FINANCE_ONE_FILE=1` 切换 onefile 构建分支；默认 onedir（`EXE(exclude_binaries=True) + COLLECT`）。
- `scripts/build_exe.py`（`python -m scripts.build_exe [--onefile]`）：
  - `missing_prereqs(root: Path) -> list[str]`：检查 `frontend/dist/index.html`、`backend/static/m.html`、`config/config.toml`、`config/column_mapping.yaml`、`config/secrets.env.example` 是否存在，返回可读缺失项；缺失则打印并返回 1。
  - 构建：调用 `sys.executable -m PyInstaller --noconfirm --clean --distpath release --workpath build exe_packaging/FinanceAssistant.spec`；`--onefile` 时传 `FINANCE_ONE_FILE=1`。
  - 完成打印输出路径（onedir：`release/FinanceAssistant/FinanceAssistant.exe`；onefile：`release/FinanceAssistant.exe`）。
- `.gitignore` 增加 `build/`、`release/`（`exe_packaging/FinanceAssistant.spec` 与 `requirements-build.txt` 进 git）。

### 7.5 运行期与安全边界

- EXE 仍监听 `mobile.enabled` 决定的 host/port；手机访问中间件、token、Host/CSRF 校验原样生效。
- 二维码/链接使用本次实际端口；Windows 防火墙需要允许 `FinanceAssistant.exe`（首次监听弹出提示时允许）。
- 控制台/日志中不打印 token 或 `secrets.env` 内容；分发包不含用户数据。
- 首次运行若 `config.toml` 缺失且资源模板也缺失，给出可读错误退出，而不是生成空配置。
- 解析相对 `sheet.path`/`storage.*` 时仍以 `get_app_root()` 为根；用户可在 `config.local.toml` 指定云盘目录或外部路径。

### 7.6 与现有设计/计划的关系

- 依赖基础计划 Task 1–16（配置、主程序、静态托管、前端构建）与手机上传计划（`m.html`、路由、端口配置）。
- 打包计划会修改基础 Task 1 的 `load_settings` 默认根、`main.py` 的静态资源路径与 `.gitignore`，新增 `backend/paths.py`、`exe_packaging/`、`scripts/build_exe.py`。
- 不改数据库/数据结构；现有 pytest 全部继续通过，新增路径与构建前置检查单测。

## 8. 验收标准

在**没有安装 Python/Node 的干净 Windows 环境**（虚拟机或另一台电脑）上：

1. 解压/复制 `release/FinanceAssistant/`，双击 `FinanceAssistant.exe`，控制台显示监听，浏览器自动打开 `http://127.0.0.1:<port>`。
2. 首次运行在 exe 同级生成 `config/` 与 `data/`，默认配置模板被复制；再次启动不覆盖已修改的配置。
3. 填入 `sheet.path`、`column_mapping.yaml`、`secrets.env` 后，拖拽发票 → 确认 → 台账新增一行，备份生成。
4. 启用手机上传时，二维码地址使用实际端口，手机同 Wi-Fi 扫码上传 → 桌面收件箱确认写入；防火墙允许 exe 后可访问。
5. 重启 EXE 后 `data/`（会话、收件箱、备份）仍在；用 `FINANCE_ASSISTANT_HOME` 指向另一目录时配置和数据落在该目录。
6. 可选 `--onefile` 构建同样能通过 1–5（记录启动时间与体积）。
7. 分发包内检查不到 `secrets.env`、用户 `.xlsx`、`data/` 与 API Key。
8. 现有 `pytest` 全绿，源码方式 `python -m backend.main` 仍可运行。

## 9. 留给 builder 的决策

- 控制台是否在后续版本改为无窗口/托盘（以及日志文件路径、启动失败是否弹 MessageBox）。
- 是否加应用图标、版本信息资源、安装器（Inno Setup）与代码签名（不在 v1）。
- RapidOCR/onnxruntime 在 PyInstaller 下实际需要的隐藏导入与二进制收集清单（以干净机器验收为准调整 spec）。
- onefile 是否作为正式发布产物，或仅内部构建选项。
- 是否为 EXE 增加 `--inspect-sheet`/`--run-eval` 等 CLI 子命令（v1 不做）。
- 自动打开浏览器的延迟与端口探测范围（默认 1.5s、8000–8010）。
