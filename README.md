# 财务小助手 Agent

本地网页应用：拖入发票图片 → 本地 OCR + 大模型抽取 → 人工确认 → 追加一行到已有 Excel 台账。带手写 agent 循环、可切换的云端/本地模型、可同步的会话文件与评测集。

- 基础设计：`docs/superpowers/specs/2026-12-24-invoice-agent-design.md`
- 手机拍照上传增补设计：`docs/superpowers/specs/2026-12-28-mobile-upload-design.md`
- EXE 打包增补设计：`docs/superpowers/specs/2026-12-28-exe-packaging-design.md`
- 技术学习笔记：`docs/learning-notes.md`
- 验收清单：`docs/smoke-checklist.md`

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

要求：Windows、Python 3.11+；构建前端需要 Node.js。

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

cd frontend
npm install
npm run build
cd ..

.venv\Scripts\python -m backend.main
```

浏览器打开 `http://127.0.0.1:8000`。

## 首次配置四步

1. 编辑 `config/config.toml` 的 `[sheet] path`，指向你已有的 `.xlsx` 台账。
2. 运行审计：`python -m scripts.inspect_sheet`（或 `--path <台账路径>`），确认台账可写；若含图表/宏/透视表/图片，请先另存纯数据副本。
3. 按台账表头填写 `config/column_mapping.yaml`（键是 13 个英文字段名，值是表头文本或列字母）；未映射字段不写入。
4. 复制 `config/secrets.env.example` 为 `config/secrets.env`，填入当前 profile 的 API Key（也可以设置系统环境变量，环境变量优先）。

机器相关设置（当前 profile、台账路径、存储目录、隐私模式）可写进 `config/config.local.toml`，它不进 git，并会按 key 覆盖 `config/config.toml`。

## 隐私模式

`config/config.toml` 的 `[privacy] mode`：

- `cloud_text`（默认）：云端模型只接收 OCR 文本，不发送图片。
- `local_only`：只允许本地 profile（如 Ollama）；若选了云端 profile 会在启动/切换时报配置错误，不静默降级。
- `cloud_image`：v1 未实现，会直接报配置错误。

## 跨机同步

- 代码推送到私有 git 远程；`data/`、`config/secrets.env`、`config/config.local.toml`、`*.xlsx` 都不进 git。
- `storage.sessions_dir` 可指向云盘同步文件夹（或手动拷贝 `data/sessions/`），另一台电脑即可看到会话；也可以把 `handoff.md` 当纯文本交给另一台电脑上的 agent。
- 评测素材（真实发票图片 + `gold.json`）同样用云盘/手动拷贝，不进 git。

## 评测

```bash
python -m scripts.run_eval --profiles deepseek,ollama
```

输出字段准确率、整张完全一致率与 OCR 丢失次数，报告写入 `data/eval/reports/<profile>-<timestamp>.json`。

## 常见错误

- **缺少 API Key**：检查环境变量或 `config/secrets.env` 中的 `api_key_env` 对应变量。
- **local_only 选了云端 profile**：改回本地 profile 或调整隐私模式。
- **审计被拦截**：台账含图表/宏/透视表/图片；另存纯数据副本后再写入。
- **模板/配置缺失或损坏**：检查 `config/config.toml` 与 `config/column_mapping.yaml` 是否存在且字段名合法。

## 测试

```bash
python -m pytest -q
```
