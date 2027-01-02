# 端到端验收清单

## 本机源码复核（合成数据）

- 独立 Python 3.12 虚拟环境下，`python -m pytest -q` 默认跳过未配置 `INVOICE_SAMPLE` 的 OCR 测试。指定本地合成中文文字图后，193 项通过，含真实 RapidOCR。
- 以本机回环模拟模型和临时 `.xlsx` 验证源码启动、静态首页、上传、抽取、查重、重启找回确认卡、确认后仅新增一行并备份、评测脚本。浏览器验证了切换会话、同轮逐张决定、非法金额改正、继续中断队列及手机页模拟状态变化。
- 本机临时 onedir 构建和启动检查不等于净机验证。以下历史记录中的真实手机、真实发票、实际模型和干净 Windows 验收仍需单独进行。

## 历史验收记录

> 2026-12-30 记录：自动化测试已通过（`python -m pytest -q`）；真实素材验收需要真实发票 ≥3 张、真实台账副本、真实云端 API Key 与可选 Ollama。下方真实素材项当前标记为待执行。

## 自动化验证（已执行）

- [x] `python -m pytest -q`：全部单元测试通过（1 个 integration 测试因无 `INVOICE_SAMPLE`/rapidocr 而跳过）
- [x] 前端构建：`cd frontend && npm run build` 生成 `frontend/dist/index.html`
- [x] 静态托管冒烟：TestClient `GET /` 返回 200 且包含 `id="app"`

## 手机上传自动化验证（已执行）

- [x] `tests/test_mobile_api.py`、`tests/test_inbox_api.py`、`tests/test_mobile_access.py`、`tests/test_inbox_worker.py`、`tests/test_concurrency.py` 通过
- [x] 前端在新增手机上传面板后重新 `npm run build` 成功

## 手机上传真实设备验收（待用户执行）

1. [ ] 同 Wi-Fi 手机扫码进入 `/m`，页面显示已连接。
2. [ ] 连续拍 3 张真实发票 → 桌面收件箱 3 条，逐条确认后台账各多一行，字段人工核对。
3. [ ] 非发票截图 → `failed`/无待确认，无新增行。
4. [ ] 重复上传同一张 → 提示已存在，不新增行。
5. [ ] 台账含图表（副本）→ 确认被拒、原文件不变。
6. [ ] 刷新二维码后旧手机页面上传 → 401 提示重新扫码。
7. [ ] 关闭电脑应用后手机上传 → 显示连不上电脑的可读提示。
8. [ ] 桌面会话/设置/图片接口用手机浏览器直接访问 IP → 403。
9. [ ] 切换 `ollama` profile 后再传一张，记录小模型抽取/工具稳定性差异（如有）。

## EXE 打包验证（待执行/待用户净机验收）

自动化/构建检查（执行后勾选）：

- [ ] `python -m pytest tests/test_build_exe.py tests/test_paths.py tests/test_entry.py -v` 通过
- [ ] `python -m scripts.build_exe` 产出 `release/FinanceAssistant/FinanceAssistant.exe` 与 `_internal/`（含 `frontend/dist/index.html`、`backend/static/m.html`、RapidOCR 模型）
- [ ] 可选：`python -m scripts.build_exe --onefile` 产出 `release/FinanceAssistant.exe`

干净 Windows 环境（未安装 Python/Node）验收：

1. [ ] 复制 `release/FinanceAssistant/`，双击 exe，控制台显示监听、浏览器自动打开。
2. [ ] 首次运行在 exe 同级生成 `config/`（含默认模板）与 `data/` 子目录；修改 `config.toml` 后重启不被覆盖。
3. [ ] 配置 `sheet.path`、`column_mapping.yaml`、`secrets.env` 后，拖拽发票 → 确认 → 台账新增一行、备份生成。
4. [ ] 手机上传：二维码使用实际端口，同 Wi-Fi 扫码上传 → 桌面收件箱确认写入；防火墙允许 exe 后正常访问。
5. [ ] 重启 EXE 后 `data/` 内容仍在；移动整个目录仍可启动；设置 `FINANCE_ASSISTANT_HOME` 后配置/数据落在该目录。
6. [ ] `--onefile` 构建（如执行）通过 1–5，记录启动耗时与体积。
7. [ ] 检查 `release/` 内没有 `secrets.env`、`*.xlsx`、`data/`、API Key；`pytest` 全绿且 `python -m backend.main` 仍可运行。

## 真实素材验收（待用户执行）

准备：真实发票 ≥3 张、真实台账副本（`.xlsx`）、真实云端 API Key（如 DeepSeek）。

1. [ ] `python -m scripts.inspect_sheet` → 审计结论与实际文件相符（图表/宏/合并单元格/公式提示正确）。
2. [ ] 拖 3 张发票 → 每张确认后台账各多一行，字段与图片人工核对一致。
3. [ ] 重复拖同一张 → 不新增行，卡片提示已存在。
4. [ ] 拖一张非发票图片（截图）→ 明确报「未识别到发票字段」，不新增行。
5. [ ] 切换 `ollama` profile（先 `ollama pull qwen2.5:7b`）→ 同一张发票再走一遍，记录与小模型的差异（工具调用是否稳、抽取质量）。
6. [ ] `python -m scripts.run_eval --profiles deepseek,ollama` → 产出对比报告。
7. [ ] 生成 handoff → 打开 `data/sessions/<id>/handoff.md`，确认可读、可直接交给另一个 agent。
8. [ ] 备份存在 `data/backups/`，台账原文件表头/其它行未被改动。
