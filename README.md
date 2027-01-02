# 财务小助手 Agent

本地网页应用：拖入发票图片 → 本地 OCR + 大模型抽取 → 人工确认 → 追加一行到已有 Excel 台账。带手写 agent 循环、可切换的云端/本地模型、可同步的会话文件与评测集。

- 基础设计：`docs/superpowers/specs/2026-12-24-invoice-agent-design.md`
- 手机拍照上传增补设计：`docs/superpowers/specs/2026-12-28-mobile-upload-design.md`
- EXE 打包增补设计：`docs/superpowers/specs/2026-12-28-exe-packaging-design.md`
- 技术学习笔记：`docs/learning-notes.md`
- 验收清单：`docs/smoke-checklist.md`
- [2027-01-02 修改说明：台账查重、确认恢复与升级注意事项](docs/changes-2027-01-02.md)

## 架构

```
浏览器 (Vue 3 + Vite)
   │  HTTP / JSON / multipart
   ▼
FastAPI (backend/main.py)
   ├─ AgentLoop：消息 → provider.chat → tool_calls → ToolRegistry.execute → 回填 → 循环
   ├─ SessionStore：data/sessions/<id>/{meta.json, messages.jsonl, handoff.md}
   ├─ 发票工具：parse_invoice / find_invoice / list_recent_invoices / append_invoice(需确认)
   └─ Invoice 链路：OCR(RapidOCR) → extract(LLM) → InvoiceRecord → sheet.py(审计/映射/查重/备份/追加)
        │
        ├─ Provider：OpenAI 兼容 /v1/chat/completions（云端或 Ollama）
        └─ 用户台账：已有 .xlsx（按 config/column_mapping.yaml 映射，只追加一行）
```

## 启动步骤

要求：Windows、Python 3.11+；构建前端需要 Node.js。以下命令在仓库根目录的 PowerShell 中执行，不需要激活环境或修改系统执行策略。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q

npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
```

已有 `.venv` 和 `frontend/dist` 时可跳过上述准备。在 VS Code 选择本项目的 `.venv\Scripts\python.exe`。测试不需要在线模型，实际启动前请先完成下方配置。

```powershell
.\.venv\Scripts\python.exe -m backend.main
```

浏览器打开 `http://127.0.0.1:8000`。源码模式遵循 `[mobile] port`；关闭手机入口时也使用该端口，只监听 `127.0.0.1`。

## 首次配置四步

1. 在 `config/config.local.toml` 的 `[sheet] path` 指向已有的 `.xlsx` **副本**。相对路径以应用根目录为准。`sheet_name` 为空时用第一个工作表，`header_row` 为从 1 开始的表头行号。
2. 运行审计：`.\.venv\Scripts\python.exe -m scripts.inspect_sheet`（或 `--path <台账路径>`），检查工作簿结构；若含图表/宏/透视表/图片，请先另存纯数据副本。
3. 按表头填写 `config/column_mapping.yaml`（键是 13 个英文字段名，值是表头文本或列字母）。至少映射 `invoice_number`。如需区分同号不同代码的票据，另映射 `invoice_code`。不要把两个字段映射到同一列。
4. 默认 `deepseek` 需要相应的 API Key。可复制 `config/secrets.env.example` 为 `config/secrets.env` 填写，或使用环境变量（优先）。只用本地模型时，先启动本机 Ollama、准备好支持工具调用的模型，并在本地配置里选择 `ollama`，不需要云端密钥。

机器相关设置（当前 profile、台账路径、存储目录、隐私模式）可写进 `config/config.local.toml`，它不进 git，并会按 key 覆盖 `config/config.toml`。

## 确认与查重

- 打开原会话可恢复未决卡片，页面刷新或正常重启不会自动写入。恢复的是已保存的预览，不包括浏览器里尚未提交的编辑。先确认或放弃再发新消息；同一轮多个写操作必须逐张确认。
- 如果已经处理一张、执行后续工具时中断，重开会话后点击“继续上次中断的工具调用”。已记录的决定不会重放；后面的写操作仍需单独确认。异常断电后请先核对台账与备份，Excel 和会话文件不是同一事务。
- 未映射发票代码时**仅按发票号码查重**，同号不同代码也会拦截并提示核对。映射代码列时按“代码＋号码”查重，空代码按空串处理。号码为空、日期或金额非法时先修改再确认。
- 台账实际结果看页面的“台账结果”和 Excel，而非模型生成的文字。确认后即使后续模型回复失败，也不要重复写入。每次追加前生成独立备份，先保存到台账同目录临时文件，再替换原文件。请勿让多台电脑或多个应用进程同时写同一台账。

## 隐私模式

`config/config.toml` 的 `[privacy] mode`：

- `cloud_text`（默认）：不发送图片；模型请求可包含对话、OCR 文本、工具返回的台账摘要和交接内容。只希望留在本机时用 `local_only`。
- `local_only`：只允许本地 profile（如 Ollama）；若选了云端 profile 会在启动/切换时报配置错误，不静默降级。
- `cloud_image`：v1 未实现，会直接报配置错误。

设置面板切换模型后，后续对话和手机收件箱的新抽取都使用新模型；已发出的请求不会改发。其它本地配置修改后请重启应用。

## 手机拍照上传（同一局域网）

前提：手机与运行本应用的电脑在同一可控局域网；电脑应用处于运行状态；电脑不需要安装网盘/微信等客户端。

配置（`config/config.toml`）：

- `[mobile] enabled = true`（默认开启；设为 `false` 可关闭手机入口，只绑定 `127.0.0.1`）
- `host = "0.0.0.0"`、`port = 8000`
- `[storage] inbox_dir = "data/inbox"`（手机收件箱）

使用步骤：

1. 启动 `python -m backend.main`，浏览器打开 `http://127.0.0.1:8000`。
2. 右侧「手机上传」面板显示二维码、链接与连接状态；多网卡时可在下拉中切换局域网地址。
3. 手机连同一 Wi-Fi，扫码打开手机网页；点「拍照」（系统相机）或「从相册选择」，图片会自动上传并显示识别状态。
4. 电脑端收件箱出现条目，点击打开现有确认卡片，编辑字段后确认写入台账（或放弃/失败重试）；确认前不会写台账。

防火墙与常见问题：

- 手机打不开页面：确认同一 Wi-Fi、Windows 防火墙允许 Python 进程（专用/公用网络按实际网络放行）、Wi-Fi 未开启客户端隔离；多网卡时在面板切换地址。
- 手机提示「二维码已失效」：在电脑面板点「刷新二维码」后重新扫码。
- HEIC/超大文件：仅支持 jpg/jpeg/png/bmp/webp/tif/tiff 且 ≤20MB；iPhone 的 HEIC 请用拍照按钮或导出 JPEG。
- 手机传的图片只走局域网与本地 OCR；云端模型仍只接收 OCR 文本（`cloud_text`）；手机端只上传/看状态，不做确认。
- MCP 暂不作为上传通道（它不解决局域网可达性），列为后续学习项。

## 跨机同步

- 代码推送到私有 git 远程；`data/`、`config/secrets.env`、`config/config.local.toml`、`*.xlsx` 都不进 git。
- `storage.sessions_dir` 可指向云盘同步文件夹（或手动拷贝 `data/sessions/`），另一台电脑即可看到会话；也可以把 `handoff.md` 当纯文本交给另一台电脑上的 agent。
- 评测素材（真实发票图片 + `gold.json`）同样用云盘/手动拷贝，不进 git。

## 评测

```powershell
.\.venv\Scripts\python.exe -m scripts.run_eval --profiles deepseek,ollama
```

输出字段准确率、整张完全一致率与 OCR 丢失次数，报告写入 `data/eval/reports/<profile>-<timestamp>.json`。运行前会检查每个 profile 的隐私模式与配置；`local_only` 时不能包含云端 profile。`gold.json` 可为 `{"a.jpg":{"invoice_number":"00123","total":"113.00"}}` 或 `image`、`expected` 组成的对象列表。空值不计分；每张图至少需要一项非空标注，不接受未知字段。OCR 命中是文本匹配提示，不代表字段识别必然正确。

## 常见错误

- **缺少 API Key**：检查环境变量或 `config/secrets.env` 中的 `api_key_env` 对应变量。
- **local_only 选了云端 profile**：改回本地 profile 或调整隐私模式。
- **审计被拦截**：台账含图表/宏/透视表/图片；另存纯数据副本后再写入。
- **模板/配置缺失或损坏**：检查 `config/config.toml` 与 `config/column_mapping.yaml` 是否存在且字段名合法。

## 打包为 Windows 便携 EXE

前置：Windows 10/11 x64；构建机需要 Python 3.11+ 和 Node.js；目标电脑不需要 Python/Node。

```bash
.venv\Scripts\python -m pip install -r requirements-build.txt
cd frontend
npm install
npm run build
cd ..
.venv\Scripts\python -m scripts.build_exe
```

产物：`release/FinanceAssistant/FinanceAssistant.exe`（PyInstaller onedir 便携目录；整个目录可直接压缩分发）。可选单文件构建：`python -m scripts.build_exe --onefile` → `release/FinanceAssistant.exe`（启动稍慢、体积更集中）。

交付物布局：exe 同级的 `config/`（首次运行从内置模板复制 `config.toml`、`column_mapping.yaml`、`secrets.env.example`）与 `data/{uploads,inbox,sessions,backups,eval}`；只读资源（`frontend/dist`、`backend/static/m.html`、RapidOCR 模型、onnxruntime DLL、默认配置模板）在 `_internal/`。已存在的配置绝不会被覆盖。

- 数据/配置重定向：设置环境变量 `FINANCE_ASSISTANT_HOME` 指向另一目录，首次运行会在该目录初始化 `config/` 与 `data/`。
- 端口：默认 8000；被占用时在 8000–8010 自动选空闲端口，浏览器 URL 与手机二维码使用实际端口。`--no-browser` 或 `FINANCE_ASSISTANT_NO_BROWSER=1` 可关闭自动打开浏览器。
- 防火墙：手机上传需要允许 `FinanceAssistant.exe` 通过 Windows 防火墙（同 Wi-Fi）。
- 未签名 exe 可能触发 Windows SmartScreen 提示，需手动确认；正式分发可后续加代码签名/安装器。
- 升级：替换 `FinanceAssistant.exe` 与 `_internal/`，保留外部的 `config/` 与 `data/`。
- 构建时若旧便携目录中含运行配置、台账、数据或其它额外文件，脚本会停止。请先备份并移走旧目录，避免 PyInstaller 覆盖它。
- 分发包不包含 `config/secrets.env`、用户 `.xlsx`、`data/`、API Key；请勿手工放进发布目录。
- 源码运行方式（`python -m backend.main`）保持不变；`scripts/inspect_sheet.py`、`scripts/run_eval.py` 仍从源码运行。

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

普通测试使用临时台账和预设模型。未指定 `INVOICE_SAMPLE` 时跳过一项 OCR 集成测试；可在当前终端将它指向一张含“发票”字样的本地合成图片后复跑。该项只运行本地 RapidOCR。
