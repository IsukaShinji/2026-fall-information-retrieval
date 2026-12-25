# I4.1 附件直链端点
- 结论：通过；仅 `rag/answer/i4_ui` 副本新增 `/attachments`，`rag/current` 仍为 `3d4a4461…`。
- 映射：`~/search3_work/html/<sha1[:2]>/<sha1>.html`；3 个样例的 manifest `content_path` 与本地文件均存在。
- 验收：12 页筛选中取 5 个有附件页（1–6 条）与 5 个无附件页；命中 5、空 5、异常 0。
- 延迟：冷 12 请求 p95 `8.741 ms`（≤300）；热 50 请求 p95 `1.277 ms`（≤10）。
- 同参：5 条 query 的 `/search` 与 `/ask` sha1 列表均与 8765 完全一致；未 fetch/HEAD 外部附件。
- 复跑：`~/search3_venv/bin/python -B rag/answer/i4_1_attachments.py`（需先起 8765/8767）。
