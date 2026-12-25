# H15-lite 报告（2026-11-25）

**结论**：写死哈希数字已去数字化，唯一口径在 `rag/EVIDENCE.md`；数据卡与 MANIFEST 指向已修正。
- 去数字化：EVIDENCE 保留唯一口径“截至 H14：49 份 450 条有效、450/450；后续以 `find rag -name SHA256SUMS` 复验为准”；README/SUBMIT/交接均改为引用 EVIDENCE，README 复核无数字残留。
- 数据卡：`/ask` 冒烟改指 `rag/h13/h13_ask6.json`；MANIFEST 末尾补 `h14_regress.py`。
- 哈希：g1/h6/current 已重算；全仓 `49` 份 `450` 条有效、`450/450`、注释 1；未新增归档目录。
- 收工：8765/8766 无监听；缓存/临时文件 0；`sync` 已执行；server `cd155cb8…` 双份、index `6d8aa1d8…`、三库 mtime 未变；WSL 可关。
- 未改检索/时间/实体/prompt/judge/索引/sidecar；未读 test。
