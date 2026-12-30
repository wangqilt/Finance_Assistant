# 财务小助手 Agent 设计文档

- 日期：2026-12-24
- 状态：已批准（2026-12-25）；2026-12-28 增补手机拍照上传与 Windows 便携 EXE 打包（增补设计均已批准）
- 项目位置：`D:\Code\Private\Finance_Assistant`（独立 git 仓库；不引用 `appapiautotest` 的任何代码）

## 1. 意图与为什么

用户要**通过自己开发一个 agent 应用来学习 AI agent 开发**，同时这个应用要能长期用于财务工作。

- 第一个（也是当前唯一的）功能：拖一张发票图片进本地网页，识别发票信息，归档到用户已有的 Excel 台账。
- 后续会不断增加功能（如按月汇总、查询、报销单），所以工具与字段要易于扩展。
- 大模型要能在云端（GPT / DeepSeek / Qwen）和本地轻量开源模型之间切换。
- 用户在多台电脑间工作，除代码外，**对话上下文**也要能同步——以保存的文件形式，交给另一台电脑的 agent 接着分析。

选择「从头手写」而不是框架，是因为学习目标本身就是**理解并亲手实现 agent 的每个环节**（工具调用、结构化输出、上下文管理、评测），而不是最快用上。

## 2. 目标

1. 拖拽发票图片 → 本地 OCR → 大模型抽出结构化字段 → 用户确认 → 追加一行到已有 `.xlsx` 台账。
2. 同一个应用里有一个手写的、可读的 agent 循环：模型决定调用哪些工具、多轮完成对话，聊天里同样可以完成归档。
3. 通过一份配置文件切换模型 profile：云端（OpenAI 兼容接口）与本地（Ollama，OpenAI 兼容接口）零代码切换。
4. 每个会话落盘为可读文件，附一份 `handoff.md` 交接摘要，随项目目录换机同步。
5. 有 ≥10 张真实发票构成的评测集，可对不同模型/prompt 跑出逐字段准确率。
6. 过程中每引入一项技术，在 README/学习笔记里写清「它解决了什么、为什么选它」。
7. 同一可控局域网内，手机扫码打开网页拍照或选图，自动上传到电脑的独立「手机收件箱」；电脑自动识别，桌面人工确认后才入账，手机端不安装 App、不做确认。详见 `2026-12-28-mobile-upload-design.md`。
8. 可构建为不依赖目标机器 Python/Node 的 Windows 便携 EXE（PyInstaller onedir 主交付，onefile 可选）；配置、密钥、数据与台账外置。详见 `2026-12-28-exe-packaging-design.md`。

## 3. 非目标（v1 不做）

- 多用户、登录、部署到公网服务器；桌面仅本机使用，手机只通过局域网访问受限上传入口。
- 流式输出（SSE 流式返回作为后续学习项）、语音、原生手机 App；手机拍照上传见 2026-12-28 增补设计。
- 会计记账逻辑、税务合规校验、发票真伪查验。
- 自动把识别结果做到 100% 准确——人工确认是设计的一部分。
- 图形化的列映射编辑器（v1 用一份 YAML 映射文件 + 一个打印表头的小脚本）。
- 安装器/MSI、自动更新、代码签名、Linux/macOS 打包；v1 只交付 Windows 便携目录（可选单文件 exe），EXE 不替代源码开发运行，也不打包 CLI 子命令。

## 4. 反目标（技术上能做出来也算失败）

- agent 的核心循环被框架或低代码平台藏起来，学不到东西。
- 为「方便扩展」提前抽出一堆没人用的接口/抽象层。
- 逼本地小模型直接看发票图片。
- 为了跑通 demo 而把「确认后写入」这类安全闸门省掉。

## 5. 约束

- Windows 本地运行（项目目录 `D:\Code\Private\Finance_Assistant`），Python 3.11/3.12 + Node.js（Vue 构建）。
- 独立 git 仓库，**不参考 `appapiautotest` 仓库任何内容**。
- 手机上传仅限手机与电脑处于同一可控局域网：手机用浏览器扫码拍照/选图，不装原生 App；局域网 HTTP，图片不经过云端，详见增补设计。
- Windows EXE 打包只作为交付方式：构建机需要 Python/Node，目标机不需要；只读资源来自 PyInstaller 资源目录，配置/密钥/数据/台账必须在 EXE 外部可写目录，详见打包增补设计。
- 台账是用户**已有的 `.xlsx`**，列名/列顺序由用户定，必须按映射写入，不能改动表结构。
- 所有云端与本地模型统一走 **OpenAI 兼容 `/v1/chat/completions`** 协议（含 `tools` / `tool_calls`）。
- 本地模型需在无高端 GPU 的普通笔记本上可跑（Ollama，7B 级，量化）。
- 发票是财务数据：**默认只把 OCR 文本发给云端模型，不上传图片**；隐私模式可配置。
- 本地 OCR 引擎：RapidOCR（onnxruntime，离线、中英混合、Windows 安装简单）为默认；OCR 层做成适配器接口以便替换为 PaddleOCR 或多模态模型。
- 评测素材：用户已有 ≥10 张真实发票图片。

## 6. 路线选择

| 路线 | 做法 | 取舍 | 结论 |
|---|---|---|---|
| 一 | 手写最小 agent 内核（消息→模型→tool_calls→执行→回填→循环）+ FastAPI + Vue 单页 + 文件落盘 | 学习价值最高；本地模型兼容好；前期要自己处理重试/解析容错 | **选中** |
| 二 | 直接用 LangGraph / LangChain 编排 | 上手快、生态多；核心循环被框架藏起来，学不到底层 | 后续做「同流程重写对照」的进阶项 |
| 三 | Dify / Coze 等低代码平台，或只做 MCP 工具 | 几天就能用 | 排除：内核是黑盒，学不到 agent 开发 |

选路线一后，学习路径自然长出：先用云端强模型跑通发票归档 → 换本地小模型，真实撞上「工具调用不稳、JSON 不听话」→ 建评测集量化解 → 后再用 LangGraph 重写同一流程做对照。

## 7. 已定的设计

### 7.1 目录结构（平铺、少抽象）

```
Finance_Assistant/
├─ backend/
│  ├─ main.py              # FastAPI：API + 静态托管构建后的前端
│  ├─ config.py            # 读取 config/config.toml、环境变量
│  ├─ paths.py             # 资源根/可写应用根/首次运行目录初始化
│  ├─ providers/
│  │  └─ openai_compat.py  # 唯一的 LLM 客户端（chat + tools）
│  ├─ agent/
│  │  ├─ loop.py           # 手写 agent 循环
│  │  ├─ tools.py          # 工具注册表 + schema 生成 + 执行
│  │  └─ session.py        # 会话读写（JSONL）+ handoff.md
│  ├─ invoice/
│  │  ├─ schema.py         # InvoiceRecord (Pydantic) + 字段说明
│  │  ├─ ocr.py            # OCR 适配器接口 + RapidOCR 实现
│  │  ├─ extract.py        # OCR 文本 → InvoiceRecord（LLM 结构化抽取）
│  │  └─ sheet.py          # xlsx 读取、列映射、追加行、查重
│  ├─ inbox/               # 手机收件箱：存储 + 后台处理
│  │  ├─ models.py
│  │  ├─ store.py
│  │  └─ worker.py
│  ├─ mobile.py            # 手机上传入口、token、二维码/局域网链接
│  └─ static/m.html        # 手机拍照页（原生 HTML + JS）
├─ frontend/               # Vue 3 + Vite
│  └─ src/… (见 7.7)
├─ config/
│  ├─ config.toml          # profile、表格路径、隐私模式等
│  ├─ column_mapping.yaml  # 发票字段 → 台账列
│  └─ secrets.env          # API Key（.gitignore）
├─ data/
│  ├─ uploads/             # 上传原图（.gitignore 可选）
│  ├─ inbox/               # 手机上传的收件箱条目（JSON）
│  ├─ sessions/            # 每个会话一个目录
│  └─ eval/                # 评测集 cases/ 与 reports/
├─ exe_packaging/
│  ├─ entry.py             # 冻结入口（端口探测、自动开浏览器、启动 uvicorn）
│  └─ FinanceAssistant.spec
├─ scripts/
│  ├─ inspect_sheet.py     # 打印 xlsx 表头，辅助填写 column_mapping
│  ├─ run_eval.py          # 跑评测集
│  └─ build_exe.py         # PyInstaller 打包脚本
├─ tests/                  # pytest 单测（映射、去重、schema、loop mock）
└─ docs/superpowers/…
```

### 7.2 配置

`config/config.toml`：

```toml
[active]
profile = "deepseek"          # 当前使用哪个模型 profile

[profiles.deepseek]
base_url = "https://api.deepseek.com/v1"
model = "deepseek-chat"
api_key_env = "DEEPSEEK_API_KEY"
location = "cloud"            # cloud | local

[profiles.qwen]
base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
model = "qwen-plus"
api_key_env = "DASHSCOPE_API_KEY"
location = "cloud"

[profiles.openai]
base_url = "https://api.openai.com/v1"
model = "gpt-4o-mini"
api_key_env = "OPENAI_API_KEY"
location = "cloud"

[profiles.ollama]
base_url = "http://localhost:11434/v1"
model = "qwen2.5:7b"          # 任意已 pull 的本地模型
api_key_env = ""              # Ollama 不需要 key
location = "local"

[privacy]
mode = "cloud_text"           # local_only | cloud_text | cloud_image
                              # local_only: 只用本地 OCR+本地模型
                              # cloud_text: 云端只收 OCR 文本（默认）
                              # cloud_image: 允许把图片发给云端多模态模型（二阶段）

[sheet]
path = "D:/财务/发票台账.xlsx"  # 指向用户已有表格
sheet_name = ""               # 空 = 第一个工作表
header_row = 1

[agent]
max_turns = 8                 # 单轮对话内最多工具调用轮数

[storage]
sessions_dir = "data/sessions"  # 可指向云盘同步文件夹，实现会话跨机同步
uploads_dir = "data/uploads"
backups_dir = "data/backups"
eval_dir = "data/eval"
```

- **分层配置**：`config/config.toml` 是随仓库共享的默认值（profiles、privacy、agent、storage 默认路径）；`config/config.local.toml` 若存在则按 key 覆盖它，存**每台机器不同**的设置：`active.profile`、`sheet.path`、`storage.*`、`privacy.mode`（可为空文件）。设置面板的修改写进 `config.local.toml`，避免两台机器在共享文件上冲突。
- API Key 不写进 toml：从 `config/secrets.env` 或系统环境变量读取，按 `api_key_env` 指定的变量名。
- `location = "cloud"` 且 `privacy.mode = "local_only"` 时，选到云端 profile 直接报配置错误，不静默降级。
- `location = "cloud"` 时若 `privacy.mode = "cloud_text"`，调用前日志/界面明确显示「只发送文本」。

`config/column_mapping.yaml`：键是 `InvoiceRecord` 的英文字段名，值是台账表头文本（或列字母）；未出现的字段不写入。

```yaml
# 键 = InvoiceRecord 英文字段名；值 = 台账表头文本（或列字母）
invoice_number: 发票号码
issue_date: 开票日期
seller_name: 销售方
amount_excl_tax: 金额(不含税)
tax_amount: 税额
total: 价税合计
```

### 7.3 LLM provider 层

- 只有一个客户端：`OpenAICompatProvider`，封装 `base_url / api_key / model`，提供 `chat(messages, tools) -> {content, tool_calls}`（非流式）。
- 云端与本地同一协议，换模型 = 改 `config.toml` 的 `profile`（或设置面板切换）。
- `messages` 使用 OpenAI 格式（`system` / `user` / `assistant` / `tool`），tool_calls 原样回填。
- 适配记录：`finish_reason`、usage 写进会话日志，便于以后分析成本。

### 7.4 发票数据模型 `InvoiceRecord`（canonical 字段）

Pydantic 模型，所有字段可空（缺失记 `null`，**禁止编造**）：

| 字段 | 含义 | 说明 |
|---|---|---|
| `invoice_type` | 发票类型 | 增值税专用/普通发票、电子发票等 |
| `invoice_code` | 发票代码 | 全电发票可能没有 |
| `invoice_number` | 发票号码 | 去重主键之一 |
| `issue_date` | 开票日期 | 归一化为 `YYYY-MM-DD` |
| `buyer_name` / `buyer_tax_id` | 购买方名称 / 税号 | |
| `seller_name` / `seller_tax_id` | 销售方名称 / 税号 | |
| `items` | 项目名称 | 多行用 `;` 连接 |
| `amount_excl_tax` | 金额（不含税） | 数字，两位小数 |
| `tax_rate` | 税率 | 如 `0.13` 或 `13%`，统一存百分比字符串或小数由 schema 定 |
| `tax_amount` | 税额 | 数字，两位小数 |
| `total` | 价税合计 | 数字，两位小数 |

- 金额、日期做归一化（去千分位、全角转半角、`2026年1月5日`→`2026-01-05`）。
- **字段命名约定**：统一使用英文 snake_case——`InvoiceRecord`、给 LLM 的 JSON schema、`column_mapping.yaml` 的键、`gold.json` 都用这一套；中文标签只用于界面显示和给模型的字段说明。四处的 key 不再另设别名。
- 字段的中文说明放在 schema 旁，供抽取 prompt 生成与映射参考。
- 扩展字段 = 往 `InvoiceRecord` 加字段 + 在 `column_mapping.yaml` 加一行。

### 7.5 抽取：OCR 文本 → InvoiceRecord

- 流程：`RapidOCR(image) → list[text]`，再把这堆文本（保留行顺序）交给 LLM，要求按 `InvoiceRecord` JSON 输出，用 Pydantic 校验。
- 对接方式：优先用 `tools` 里的 function 描述或 JSON 模式让模型返回 JSON；校验失败时把校验错误回给模型重试一次（`max_retries = 1`），再失败返回空字段并标注「抽取失败」——不静默造数据。
- 本地 OCR 只做识别，不做版面/语义；LLM 只做「整理成字段」和对话推理。图片永远不直接进本地小模型。
- OCR 结果是确定性、可缓存的：同一图片只识别一次，缓存 OCR 文本。

### 7.6 工具（tools）

工具注册表：每个工具是一个函数 + Pydantic 入参模型（从模型自动生成 JSON schema 给 LLM）+ 一句说明。新增功能 = 加一个工具函数并登记。

v1 的四个工具：

| 工具 | 作用 | 是否需确认 |
|---|---|---|
| `parse_invoice(image_id)` | 对该图片跑 OCR + 结构化抽取，返回 `{record, ocr_text}` | 否（只读） |
| `find_invoice(invoice_code, invoice_number)` | 在台账中查该发票是否已存在，返回已有行摘要 | 否（只读） |
| `list_recent_invoices(limit=5)` | 最近写入的 N 条 | 否（只读） |
| `append_invoice(record)` | 把一条 `InvoiceRecord` 追加到台账 | **是：人工确认闸门** |

**确认闸门（human-in-the-loop）**：agent 调 `append_invoice` 时不直接写文件，而是生成一个待确认动作（含字段预览），agent 循环暂停并把卡片推给前端；用户可修改字段或取消；确认后后端真正写入 `.xlsx`，再把「已写入 / 已取消」作为工具结果回填，agent 继续输出最终回答。`append_invoice` 前 agent 应先调 `find_invoice` 查重；若重复，返回重复行摘要并在卡片上提示「已存在」。

**写入规则**：

- **列映射**：按 `column_mapping.yaml`（键是英文字段名，值是表头文本或列字母）写入对应列；未映射的字段不写；只追加一行，不改表头、不改其它行；写入用 `openpyxl`。
- **去重（服务端强制，不依赖模型自觉）**：`append_invoice` 在写入前自行按 `(invoice_code or "", invoice_number)` 查重；已存在则**拒绝写入**并把已有行摘要作为工具结果返回。`invoice_number` 为空也拒绝写入，提示用户先在确认卡片里补全。v1 不提供「强制重复写入」开关——确实重复就让用户自己删行。`find_invoice(invoice_code, invoice_number)` 与去重逻辑共用同一个实现（全电发票没有发票代码，所以键包含代码、允许代码为空）。
- **写前审计**：`sheet.py` 第一次写某个工作簿前（以及 `scripts/inspect_sheet.py` 单独跑时）检查该文件是否含合并单元格、图表、图片、透视表、数据验证、条件格式、公式、宏（`.xlsm`）、外部链接。含宏/图表/透视表 → **拒绝用 openpyxl 写入**，提示用户「另存一份纯数据副本」再用；含合并单元格/公式 → 报告列出位置，确认卡片上提示。用户目前不清楚自己台账的内部结构，所以这一步必须在第一次写入前跑，`inspect_sheet.py` 的报告打印到终端给人看。
- **备份**：每次写入前把原文件复制到 `data/backups/<name>-<YYYYMMDD-HHMMSS>.xlsx`。写失败时原文件不动，把失败原因作为工具结果告诉 agent。

### 7.7 前端（Vue 3 + Vite，纯 JS，单页）

页面：**左侧会话列表 | 中间聊天区 | 右侧/底部发票拖拽与确认区**。

- `DropZone`：拖入图片（也支持点选）→ `POST /api/uploads` 拿 `image_id` → 自动作为一条用户消息「归档这张发票」发进当前会话（用户可补充文字）；显示缩略图。
- `ChatPanel`：消息气泡；工具调用折叠显示（工具名、入参、结果摘要）；模型当前 profile 展示在顶部。
- `InvoiceConfirmCard`：`append_invoice` 触发时出现：可编辑字段表单（显示为空的字段可手填）、「已存在」警告、确认 / 放弃按钮。
- `SettingsPanel`：切换 profile（下拉，标注 cloud/local）、只读展示表格路径与隐私模式；其余配置仍在 `config.toml` 文件里改。
- 开发期 Vite dev server 代理 `/api` 到 FastAPI；构建产物由 FastAPI 静态托管，日常启动就是「起一个 Python 进程，浏览器打开 localhost」。

### 7.8 会话持久化与跨机同步

每个会话一个目录 `data/sessions/<session-id>/`：

- `meta.json`：会话标题、创建时间、使用的 profile、模型名。
- `messages.jsonl`：逐条记录 user / assistant / tool_call / tool_result / 确认事件（含时间戳）。
- `handoff.md`：按需生成的交接摘要（用户点「生成交接」或会话结束时可触发），内容：这次会话的目标、已完成动作（写了哪几张发票）、关键数据/文件路径、未决问题、下一步建议。靠 LLM 依据 `messages.jsonl` 生成。

同步方式（用户已定）：**代码走私有 git 远程，数据不进 git**。

- `.gitignore` 排除整个 `data/`（含 sessions、uploads、eval 的图片与 gold.json、reports、backups）、`config/secrets.env`、`config/config.local.toml`、`*.xlsx`。
- 会话的跨机同步：把 `config.local.toml` 的 `storage.sessions_dir` 指向云盘同步文件夹（或手动拷贝 `data/sessions/`）；另一台电脑打开后会话列表直接可见。或把 `handoff.md` 当纯文本交给另一台电脑上的其他 agent 分析。
- 评测集（真实发票图片 + `gold.json`）同样不进 git，用云盘/手动拷贝在两台机器间带。

### 7.9 评测

- `data/eval/cases/` 放 ≥10 张真实发票图片 + `gold.json`（每张的期望字段，可只标关心的字段）。用户手头已有真实发票。
- `scripts/run_eval.py`：对指定 profile 列表，直接调用 `parse_invoice` 同一条抽取链路（不走 agent loop，保证可重复），输出：
  - 逐字段准确率（归一化后比较；空期望字段不计入）；
  - 整张完全一致率；
  - **OCR 层 vs LLM 层**分开看：期望值归一化后是否出现在 OCR 文本里，以区分是 OCR 丢字还是模型抽错。
- 结果写到 `data/eval/reports/<profile>-<timestamp>.json` 并打印 Markdown 对比表。
- 用途：改 prompt、换模型、换 OCR 时跑一遍就知道有没有变差；也是「本地小模型 vs 云端强模型」的量化对照。

### 7.10 里程碑（给 planner 的粗粒度参考）

- **M0 骨架**：目录、config、provider 层、FastAPI 起服务、Vue 页面能聊天（无工具），跑通一个云端 profile。
- **M1 发票主链**：上传接口、OCR 适配器、`parse_invoice`、`append_invoice` + 确认卡片、`sheet.py` + `column_mapping` + `inspect_sheet.py`、`find_invoice`；拖图 → 确认 → 入表的完整闭环，pytest 覆盖 mapping/去重/schema。
- **M2 本地模型**：`ollama` profile 跑通 + 记录小模型工具调用不稳的处理（更严的 schema、few-shot、工具拆分）。
- **M3 评测**：标注 `gold.json`、`run_eval.py`，对至少一个云端 profile 和一个本地 profile 出对比报告。
- **M4 会话与打磨**：`handoff.md`、会话恢复、设置面板、SSE 流式（学习项）。
- **M5 手机拍照上传（2026-12-28 增补）**：局域网手机网页扫码/拍照上传、独立收件箱、桌面确认；详见 `2026-12-28-mobile-upload-design.md`。
- **M6 Windows 便携 EXE 打包（2026-12-28 增补）**：PyInstaller onedir（onefile 可选）、资源/数据路径分离、首次运行初始化、干净环境验收；详见 `2026-12-28-exe-packaging-design.md`。
- **后续（非 v1）**：LangGraph 重写对照、MCP server 封装、更多工具（按月汇总、报销单）、`cloud_image` 多模态抽取路径。

### 7.11 手机拍照上传（2026-12-28 增补）

同一可控局域网内，手机扫码打开电脑上的手机网页，拍照或选图后自动上传；电脑端自动 OCR + 抽取，进入独立「手机收件箱」，由桌面人工确认后才写台账。手机端只上传、看状态，不做确认，不安装原生 App；局域网 HTTP + 短时效 token；桌面 API 只允许本机访问。完整设计见 `2026-12-28-mobile-upload-design.md`。

### 7.12 Windows 便携 EXE 打包（2026-12-28 增补）

应用可在 Windows 上打包为 `release/FinanceAssistant/FinanceAssistant.exe`（PyInstaller onedir；`--onefile` 可选），目标机器无需安装 Python/Node。只读资源（前端构建产物、手机页、RapidOCR 模型/onnxruntime DLL、默认配置模板）放在 PyInstaller 资源目录；配置、密钥、`data/`、台账放在 EXE 同级或 `FINANCE_ASSISTANT_HOME` 指定的可写目录，首次运行复制缺失模板、绝不覆盖已有文件。端口 8000 被占用时自动选下一个空闲端口，浏览器与手机二维码使用实际端口。完整设计见 `2026-12-28-exe-packaging-design.md`。

## 8. 留给 builder 的决策

- 具体 API 路径与请求/响应 shape（只需满足上文行为）、错误提示文案。
- 前端组件拆分细节、样式（不要求精致，要求可懂、能拖拽）。
- 确认闸门「暂停/恢复」的实现方式（loop 挂起等待 vs. 两段式恢复）。
- `InvoiceRecord` 中 `tax_rate` 的存储形态、金额的数值类型细节。
- 抽取 prompt 的具体措辞与 few-shot 样例（先用真实发票迭代）。
- 会话 ID 的格式、`handoff.md` 的具体提示词。
- 单测与评测脚本的目录/命名细节。
