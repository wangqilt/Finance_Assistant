# 端到端验收清单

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
