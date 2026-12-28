# 手机拍照上传设计（财务小助手 Agent 增补）

- 日期：2026-12-28
- 状态：待批准
- 关系：基础设计见 `2026-12-24-invoice-agent-design.md`；本文件只描述「手机拍照 → 自动上传 → 电脑自动识别 → 桌面确认入账」这一增补功能
- 适用场景：手机与运行本应用的电脑**在同一可控局域网**；电脑是 Windows，应用以 Python 进程运行；电脑不能安装网盘/微信等客户端

## 1. 意图与为什么

用户希望增加一种获取发票图片的方式：**手机拍完照片，自动进入电脑上的应用**，而不是先用微信/网盘/数据线倒一次。电脑本身能上网，但不能安装网盘、微信等工具；手机与电脑通常处于同一可控局域网。

因此这次不解决「云端怎么同步文件」，而是解决**同一局域网内手机到电脑的最后一跳**：手机端用什么拍照、图片怎么安全地送到电脑、电脑收到后怎么自动识别，以及识别结果在哪里等待人工确认。识别、去重、写前审计、备份与「确认后写入」的现有安全设计全部保留。

## 2. 目标

1. 电脑端显示二维码和链接；手机扫码进入手机网页，无需安装 App。
2. 手机网页可「拍照」（系统相机）或「从相册选择」，选完自动上传，显示识别状态，可连续上传多张。
3. 电脑端收到图片后自动跑 OCR + 结构化抽取，放入**独立手机收件箱**；识别失败给出可读错误，不写台账。
4. 桌面端可查看收件箱、打开现有确认卡片、编辑字段、确认或放弃；确认后复用服务端查重、写前审计、备份与追加写入。
5. 手机与电脑网络不通、token 失效、图片非发票、重复发票等情况都有明确提示，不静默失败、不写脏数据。
6. 图片只在局域网内传输和本地 OCR；云端模型仍只接收 OCR 文本（受现有隐私模式约束）。

## 3. 非目标

- 原生手机 App、后台自动同步（不打开网页也能拍完即传）、手机端确认/编辑。
- 跨互联网访问、公网隧道、自建中转服务器、云盘/微信/邮件自动拉取。
- 手机端登录、多用户、多设备权限管理。
- HTTPS 证书与加密传输；v1 依赖「同一可控局域网」这一前提，使用局域网 HTTP。
- SSE/WebSocket 实时推送；v1 桌面端轮询收件箱。
- MCP server 封装；这是后续学习项，不作为本次上传通道。

## 4. 反目标（技术上能做出来也算失败）

- 为了手机能访问，把整个桌面 API（会话、设置、确认、图片）无保护地暴露到局域网。
- 手机上传后自动写台账，绕过人工确认。
- 为了省事复制一套写入逻辑，导致手机路径绕过 `append_record` 的查重、审计或备份。
- token 放在查询串里被日志记录，或长期写进磁盘/仓库。
- 手机上传把原图发给云端模型。

## 5. 约束

- 手机和电脑在同一可控局域网；电脑应用必须处于运行状态，否则手机链接不可达（局域网直连没有离线队列）。
- 电脑可能处于公司域环境，Windows 防火墙/网络隔离可能阻止入站；应用需要显示连通自检与排查提示。
- 手机网页使用普通 HTTP；为了不依赖 HTTPS，拍照使用 `<input type="file" accept="image/*" capture="environment">`，不使用 `getUserMedia`。
- 桌面端仍通过 `http://127.0.0.1:<port>` 使用；只有受限的手机路由允许来自局域网。
- 原图大小限制沿用 20MB；允许后缀沿用 `{.jpg,.jpeg,.png,.bmp,.webp,.tif,.tiff}`。遇到 HEIC 等不支持格式，提示用户改用拍照按钮或导出 JPEG。
- `data/`（含收件箱原图与 JSON）不进 git；跨机同步方式沿用基础设计。
- 现有 `InvoiceRecord`、`column_mapping.yaml`、去重键、审计与备份规则不变。

## 6. 方案选择

### 6.1 候选路线

| 路线 | 做法 | 取舍 | 结论 |
|---|---|---|---|
| A | 同一局域网：电脑绑局域网地址，手机扫码打开网页上传 | 无第三方、无公网、手机零安装、图片不出内网；依赖同网可达与应用运行 | **选中** |
| B | 电脑只出网：Cloudflare Tunnel / frp / VPS 中转 | 4G/5G 也能用；需额外账号或便携程序，图片经过公网/第三方，复杂度高 | 后续如需跨网络再加 |
| C | 邮件 / 企业 IM 机器人：手机发送，电脑收附件 | 电脑无需入站；依赖邮箱/IM 授权、延迟、压缩与隐私问题，网页邮箱通常只能人工下载 | 仅作为人工回退，不进 v1 |

### 6.2 MCP 的定位

MCP（Model Context Protocol）解决的是「AI 客户端如何发现和调用工具/资源」，**不是手机到电脑的文件传输协议**，也不解决 NAT/防火墙可达性。电脑上的 MCP server 手机默认同样连不上；手机端要「打开相机→拍完自动调用上传工具」，还需要支持相机与自定义工具的 MCP 客户端。因此本次不用 MCP 做上传通道。

后续可作为独立学习项：把 `parse_invoice`、`find_invoice`、`append_invoice`、收件箱查询包装成 MCP server，供电脑上的其他 AI 客户端或以后的远程客户端调用。即使那时，上传仍需 HTTP/中转作为传输层。

### 6.3 选定路线

**路线 A + 独立手机收件箱**。手机端只负责上传和看状态；电脑端自动识别，人工确认后写入。这样既满足「拍完自动进电脑」，又不破坏现有确认闸门。

## 7. 设计

### 7.1 端到端流程

```
手机浏览器                    电脑 FastAPI                         现有发票链路
    │                              │                                    │
    │ 扫码 GET /m#token=...        │                                    │
    │─────────────────────────────>│ 返回手机静态页                     │
    │ 拍照/选图                     │                                    │
    │ POST /api/mobile/uploads     │                                    │
    │  X-Mobile-Token: ...         │ 校验 token/类型/大小               │
    │─────────────────────────────>│ 存 data/uploads/<item_id>.<ext>     │
    │ {item_id, status}            │ 建 inbox 条目，入队                 │
    │<─────────────────────────────│                                    │
    │                              │ 后台顺序处理 ──────────────────────>│ OCR → 抽取
    │ GET /api/mobile/items/{id}   │                                    │ → find_existing
    │─────────────────────────────>│ 更新状态 pending/failed            │
    │ {status, error}              │                                    │
    │<─────────────────────────────│                                    │
                                   │ 桌面 GET /api/inbox（轮询）         │
                                   │ 打开条目 → 现有确认卡片             │
                                   │ 确认 → execute_confirmed ──────────>│ 查重/审计/备份/追加
                                   │ 更新 confirmed / duplicate          │
```

### 7.2 局域网访问与安全边界

这是新增的攻击面，必须明确：

- 为让手机访问，应用绑定 `0.0.0.0:<port>`；桌面用户仍访问 `http://127.0.0.1:<port>`。
- 新增一个 HTTP 中间件，按**请求来源**限制路由：

| 来源 | 允许 |
|---|---|
| 环回地址（`127.0.0.1` / `::1`，含 `::ffff:127.0.0.1`） | 全部路由（桌面使用） |
| 局域网 + 有效 token | `GET /m`、`GET /api/mobile/ping`、`POST /api/mobile/uploads`、`GET /api/mobile/items/{id}` |
| 局域网其它请求 | `403`（包括会话、设置、确认、收件箱、图片、`/docs`、`/openapi.json`） |

- `GET /m` 页面本身不含秘密，可无 token 加载；页面从 URL fragment（`#token=...`）读取 token，放进 `X-Mobile-Token` 请求头。fragment 不会发送给服务器，也不会进入访问日志。
- token 用 `secrets.token_urlsafe(24)` 生成，启动时生成、重启失效；桌面可手动「刷新二维码」生成新 token 并让旧 token 立即失效。token 不写磁盘、不进 git。
- token 比较使用常量时间比较；缺失/错误返回 `401`。上传接口另外校验后缀白名单、文件大小与文件名清洗。
- 收件箱接口和图片接口只允许环回访问；手机永远拿不到桌面会话、设置和台账路径。
- 局域网 HTTP 不加密，前提是「可控局域网」；如果以后要在不可信 Wi-Fi 使用，需另加 HTTPS/隧道，不在本次范围。
- 应用可配置 `mobile.enabled = false`；关闭时只绑定 `127.0.0.1`，手机路由不注册、访问中间件不安装。基础测试使用未含 `[mobile]` 的最小配置时默认关闭，因此现有本机 API 测试不受影响。
- **Host 校验（防 DNS 重绑定）**：中间件要求 `Host` 头的主机部分是 `localhost`、环回 IP 或私有 IPv4 字面量（不接受域名）；非法 Host 一律 `403`。二维码/链接也只用 IP 字面量。
- **CSRF 防护**：所有来自环回、会改变状态的接口（POST/PUT/DELETE，含现有聊天、确认、上传、设置切换与新增收件箱接口）要求自定义头 `X-Requested-With: finance-assistant`，并校验 `Origin`/`Referer` 为空或匹配本机 `localhost`/`127.0.0.1` 源；前端 `api.js` 统一带上该头。服务不启用 CORS，浏览器无法从第三方页面伪造该自定义头。手机路由使用 `X-Mobile-Token`，同样不接受跨域。
- **多网卡/多地址**：手机链接需要选择正确的局域网 IPv4。后端枚举候选地址（私有 IPv4、非环回、跳过 169.254；优先默认路由出站地址），`/api/mobile/link` 返回 `selected` 与 `candidates`；桌面 UI 有多个候选时提供下拉切换，二维码随之更新。v1 不做 IPv6。

**连通自检**：桌面「手机上传」面板显示二维码、链接、`last_mobile_seen_at`。手机 `ping` 成功后桌面显示「手机已连接」；手机打不开时，面板提示依次检查：同一 Wi-Fi、Windows 防火墙允许该 Python 程序、网络是否开启客户端隔离、链接 IP 是否为当前 Wi-Fi 地址。

### 7.3 手机网页

- 一个独立的、无构建依赖的静态页面（HTML + 原生 JS + 内联 CSS），由 FastAPI 在 `GET /m` 返回；不引入 Vue Router，也不需要手机安装 PWA。
- 页面内容：
  - 顶部连接状态：`已连接 / 未连接 / 二维码失效`。
  - 两个操作：「拍照」（隐藏的 `file` 输入，`capture="environment"`）与「从相册选择」（普通 `file` 输入，`accept="image/*"`）。
  - 上传列表：缩略图/文件名、`上传中 / 识别中 / 待确认 / 识别失败 / 已写入 / 已忽略`、错误文本。
- 选择文件后立即用 `FormData` 上传，成功后把 `item_id` 加入列表并轮询状态；上传期间禁用按钮，失败可重试。
- 错误文案：
  - `401` → 「二维码已失效，请在电脑上刷新二维码后重新扫码」。
  - 网络失败 → 「连不上电脑，请确认手机与电脑在同一 Wi-Fi、电脑应用已启动」。
  - 文件类型/大小不符合 → 明确说明允许的格式与 20MB 限制。
- v1 手机端不能确认、不能编辑字段、不能查看台账内容。

### 7.4 收件箱数据模型

每条手机上传对应一个收件箱条目，建议目录：

```
data/inbox/<item_id>/item.json
data/uploads/<item_id><suffix>       # 原图
```

`item.json` 示例（字段名供 planner 参考，具体模型由 builder 定）：

```json
{
  "id": "9f2c...",
  "created_at": "2026-12-28T10:32:11+08:00",
  "updated_at": "2026-12-28T10:32:18+08:00",
  "status": "pending_confirmation",
  "image_id": "9f2c...",
  "original_filename": "IMG_2043.jpg",
  "record": {"invoice_number": "12345678", "total": "113.00"},
  "ocr_text": "发票号码 12345678 ...",
  "error": null,
  "duplicate": {"发票号码": "12345678", "价税合计": "113"},
  "written_row": null
}
```

- `item_id` 同时作为 `image_id`，原图存 `uploads/<item_id><suffix>`，这样现有 `parse_invoice(image_id)` 的查找规则可直接复用。
- `record` 使用 `InvoiceRecord.model_dump(mode="json")`；`ocr_text` 可为空；`duplicate` 是处理时用 `find_existing` 得到的已有行摘要（表头 → 值），确认时仍以服务端实时查重为准。
- `item.json` 原子写入（临时文件 + `os.replace`），UTF-8、`ensure_ascii=False`。

**状态机**：

```
uploaded → processing → pending_confirmation → confirmed
                      ↘ failed → uploaded（重试）
pending_confirmation → dismissed
```

- `pending_confirmation` 期间如果用户确认时遇到重复或审计拦截，条目保持 `pending_confirmation`，并保留 `message`/错误文本供界面展示。
- 应用启动时把遗留的 `processing` 条目重置为 `uploaded` 并重新入队，避免崩溃后卡死。

### 7.5 后台处理队列

- 新增单消费者后台 worker（线程 + `queue.Queue`，或 asyncio 任务 + 线程池；builder 选实现），随 FastAPI lifespan 启动/停止。
- 串行处理，避免 OCR 模型与 LLM 调用并发、以及多个写台账动作互相干扰；处理步骤：
  1. 从 `uploads_dir` 找原图；
  2. 复用现有 OCR（含缓存）与 `extract_invoice`；
  3. 抽取失败 → `failed` + 可读错误（非发票图片同样落这里）；
  4. 成功 → `InvoiceRecord`，调用 `find_existing` 生成重复提示；
  5. 状态改为 `pending_confirmation`。
- **什么算「识别为发票」**：`extract_invoice` 返回 `error`，或 13 个字段全部为空 → `failed`，错误文案为「未识别到发票字段」或具体抽取错误；只要任一字段非空即进入 `pending_confirmation`，即使 `invoice_number` 缺失也允许（用户可在确认卡片补填，确认阶段 `append_record` 仍会拒绝空号码）。抽取 prompt 明确要求非发票/收据/截图等内容所有字段返回 `null`；若模型仍抽出一部分字段，也只进入待确认卡片由人判断，绝不自动写入。
- **并发与锁**：不能只靠 worker 单消费者。`provider.chat` 要线程安全（共享 `requests.Session` 时加锁，或每次调用新建连接）；OCR 识别与缓存写入要串行化（`CachedOcrEngine` 内部锁或共享处理锁）；所有台账写入路径（桌面聊天确认与手机收件箱确认）必须经过同一把应用级 `ledger_lock`，把「重新查重 → 审计 → 备份 → 追加 → 保存」整段包在锁内，避免 `openpyxl` 并发写/备份互相覆盖。手机 worker 仍保持单消费者，不同时处理两张图。
- 处理逻辑应抽成可直接单测的函数/类（不依赖真实 OCR/模型），worker 只负责取队列与更新状态。
- 手机上传接口立即返回，不等待 OCR/LLM；手机通过轮询看状态。

### 7.6 HTTP 接口

下表是行为契约，具体路径/shape 可由 builder 微调，但安全边界与返回值语义必须保留。

| 方法 | 路径 | 来源 | 说明 |
|---|---|---|---|
| GET | `/m` | 局域网/本机 | 返回手机静态页；无 token 也可加载 |
| GET | `/api/mobile/ping` | 手机 + token | 返回 `{status: "ok", profile}`，并更新 `last_mobile_seen_at` |
| POST | `/api/mobile/uploads` | 手机 + token | multipart `file`；保存原图、创建条目、入队；返回 `{item_id, status: "uploaded"}` |
| GET | `/api/mobile/items/{item_id}` | 手机 + token | 返回 `{id, status, error}`，供手机轮询 |
| GET | `/api/mobile/link` | 仅本机 | 返回 `{url, lan_ip, port, candidates, last_mobile_seen_at}`；可用 `?ip=...` 在候选中切换；`url` 形如 `http://10.x.x.x:8000/m#token=...` |
| GET | `/api/mobile/qr.svg` | 仅本机 | 返回上述链接（可带 `?ip=...`）的二维码 SVG（可用纯 Python 的 `segno`） |
| POST | `/api/mobile/token/rotate` | 仅本机 | 刷新 token，旧链接失效 |
| GET | `/api/inbox` | 仅本机 | 收件箱列表，按创建时间倒序；含状态、摘要字段、缩略图所需 `image_id` |
| GET | `/api/inbox/{item_id}` | 仅本机 | 条目详情（含 `record`、`ocr_text`、错误、重复提示） |
| POST | `/api/inbox/{item_id}/confirm` | 仅本机 | body `{record}`；校验并 `execute_confirmed("append_invoice", ...)` |
| POST | `/api/inbox/{item_id}/reject` | 仅本机 | 标记 `dismissed` |
| POST | `/api/inbox/{item_id}/retry` | 仅本机 | 仅允许 `failed`；重置并入队 |
| GET | `/api/images/{image_id}` | 仅本机 | 返回原图，供桌面缩略图/确认卡片预览 |

**确认语义**：

- 成功写入 → `{status: "confirmed", row, message}`，条目变 `confirmed`。
- 已存在 → `{status: "duplicate", row, message}`，不写新行，条目保留 `pending_confirmation` 供用户处理。
- 参数非法 / 审计拦截 / 台账错误 → 返回可读错误（4xx 或结构化错误），条目不变，界面显示原因。
- 确认接口绝不能跳过 `append_record` 的审计、备份、服务端查重。

### 7.7 桌面端 UI

- 在右侧新增 `MobileUploadPanel`（或同位置的「手机上传」卡片），包含：
  - 二维码（`/api/mobile/qr.svg`）、可复制链接、刷新二维码按钮；
  - 连接状态（`last_mobile_seen_at`，桌面轮询 `/api/mobile/link`）；
  - 收件箱列表：缩略图、时间、销售方/金额摘要、状态徽标、待确认数量角标；
  - 点击条目打开现有 `InvoiceConfirmCard`（用条目的 `record` 作为可编辑预览，显示 `duplicate` 警告与 `error`），确认/放弃后刷新列表。
- 桌面轮询 `/api/inbox`（建议 2 秒；页面隐藏时可降频），不引入 SSE。
- 现有聊天、拖拽上传、会话列表与设置面板保持不变；手机条目**不混入聊天会话**，保持独立收件箱。
- 桌面仍通过 `127.0.0.1` 访问；界面提示不要用局域网 IP 打开桌面页面（否则会被中间件拒绝）。

### 7.8 配置与目录变更

在 `config/config.toml` 增加（机器相关项可被 `config.local.toml` 覆盖）：

```toml
[mobile]
enabled = true
host = "0.0.0.0"
port = 8000

[storage]
inbox_dir = "data/inbox"
```

- `mobile.enabled = false` 时只绑定 `127.0.0.1`，不注册手机路由。
- `Settings` 增加 `mobile_enabled`、`mobile_host`、`mobile_port`、`inbox_dir`；启动命令 `python -m backend.main` 使用这些值。
- 目录新增 `backend/inbox/`（models/store/worker）、`backend/mobile.py`、`backend/static/m.html`、`data/inbox/`。
- 现有 `.gitignore` 已排除 `data/`，无需为收件箱单独加例外。

### 7.9 与现有模块的复用关系

- 手机上传与桌面拖拽共用 `uploads_dir` 与图片类型/大小校验；手机路径额外生成收件箱条目。
- OCR/抽取直接复用 `CachedOcrEngine` 与 `extract_invoice`，不复制 prompt 或解析逻辑。
- 确认写入直接复用 `ToolRegistry.execute_confirmed("append_invoice", record)` 或等价的共享服务函数，确保 `append_record` 的查重、审计、备份始终生效。
- 重复提示复用 `find_existing`；镜像发票号码为空时，确认阶段仍由 `append_record` 拒绝。
- 会话、handoff、评测不受影响；手机收件箱是独立数据，不参与聊天上下文。

## 8. 失败与异常处理

| 场景 | 行为 |
|---|---|
| 手机打不开页面 | 页面停留在浏览器错误页；桌面提供防火墙/同网/客户端隔离排查提示 |
| token 缺失/错误/已刷新 | `401`；手机提示重新扫码 |
| 非图片/超大文件 | `400`/`413` 与可读文案；不创建条目 |
| 非发票图片 / OCR 无字段 / 抽取失败 | 条目 `failed`，错误「未识别到发票字段」或具体原因；不写台账；可重试 |
| LLM/API Key/网络错误 | 条目 `failed`，错误可读；可重试；不写台账 |
| 重复发票 | 处理时给 `duplicate` 提示；确认时服务端再次拒绝，不新增行 |
| 审计拦截（宏/图表/透视表） | 确认返回可读错误，条目不写；用户另存纯数据副本后可再确认 |
| 写入失败 | 备份存在、原文件不动；条目保留待确认并显示原因 |
| 应用处理中崩溃 | 重启后 `processing` 重置为 `uploaded` 并重新入队；不产生半写行 |
| 桌面未运行 | 手机无法上传（同网直连的固有限制）；手机提示应用未启动 |

## 9. 测试重点

新增测试至少覆盖：

1. **访问边界**：局域网来源访问 `/api/sessions`、`/api/settings`、`/api/inbox`、`/api/images/*` 返回 403；有效 token 的手机路由可用；无效 token 返回 401；环回来源不受限。
2. **token 生命周期**：刷新后旧 token 失效；token 不写盘、不出现在链接查询串（只在 fragment）。
3. **上传**：合法图片创建条目并入队；非法后缀/超大文件不创建条目；文件名清洗与路径不可穿越。
4. **后台处理**：合法发票 → `pending_confirmation`；抽取错误或全字段为空 → `failed` 且无台账写入；缺 `invoice_number` 但有其它字段 → `pending_confirmation` 且确认时被拒；重复发票带 `duplicate` 提示。
5. **确认闸门**：确认成功后写一行并更新 `confirmed`；重复不写第二行；审计拦截不写；放弃变 `dismissed`；失败重试重新入队。
6. **崩溃恢复**：遗留 `processing` 在启动时重置并重新处理。
7. **浏览器防护**：非 IP/localhost 的 `Host` 头被拒；缺少 `X-Requested-With` 或跨源 `Origin` 的环回写请求被拒；手机 token 路由不接受跨域。
8. **并发安全**：桌面确认与手机 worker 同时写台账时，`ledger_lock` 保证串行、备份不互相覆盖；并发解析不会破坏 OCR 缓存。
9. **现状兼容**：桌面拖拽/聊天/确认流程不受影响；所有现有测试继续通过。
10. **手工冒烟**：真实手机同 Wi-Fi 扫码、连续拍 3 张、非发票截图、重复发票、刷新二维码后旧页面失效、关闭应用后手机提示不可达。

## 10. 实施顺序与对基础计划的影响

本次是中等规模增补，依赖基础计划的以下能力：配置加载（Task 1）、provider（Task 2）、工具注册表（Task 3）、会话（Task 5，非必需但共用存储风格）、`InvoiceRecord`（Task 6）、OCR（Task 7）、抽取（Task 8）、台账写入（Task 9）、发票工具（Task 10）、FastAPI 骨架（Task 12）、确认/API（Task 13）、前端（Task 14）。

建议作为独立实施计划执行，顺序：

1. 配置与收件箱模型/存储（含原子写入、状态机）。
2. 后台处理 worker（复用 OCR/抽取/查重；可用 fake 单测）。
3. 手机 token、局域网中间件、上传/状态/二维码接口。
4. 手机静态网页。
5. 桌面收件箱 UI、确认/放弃/重试接口与图片预览。
6. 访问边界、异常路径、崩溃恢复测试与真实手机验收；更新 README/学习笔记。

## 11. 留给 builder 的决策

- 包/模块与路由的最终文件名与拆分；中间件 vs 依赖注入的实现方式。
- 二维码库（建议纯 Python、可输出 SVG 的 `segno`）与 `requirements.txt` 变更。
- 收件箱列表返回的字段裁剪、缩略图缓存/尺寸处理。
- 桌面轮询间隔、页面隐藏时的降频策略。
- 手机页面的具体样式、上传进度展示、HEIC 提示文案。
- 是否提供删除收件箱条目的接口，以及删除时是否一并删除原图。
- worker 使用线程还是 asyncio；单消费者并发为 1 是否需要在配置中可调。
- 测试中模拟局域网来源的方式（TestClient 的 client 地址或中间件单元测试）。
