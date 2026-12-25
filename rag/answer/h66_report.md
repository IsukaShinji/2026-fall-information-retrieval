# H66 阶段一收口与第二阶段交接（2026-11-29）

- 结论：文档收口完成，**代码零改动**；`rag/current/SHA256SUMS` 7/7；8765/8766 无监听；`__pycache__=0`。
- 改动：交接说明（§1/§2/§3.0/§4/§5/§6/§7/§9/§14/§15）、任务板块 §84、13-期末RAG §100.53、STOP/NEXT/README/SUBMIT/EVIDENCE/数据卡。
- 新增：`项目文档/第二阶段_优化路线_20261129.md`、`项目文档/第二阶段_起步提示.md`。
- 纠偏（已按 G2 §2.2–§2.3/§5.2–§5.3、h38a_report、h57_report、h32_anomalies、h62_sample50、server.py 原文逐条核对）：
  1. `52,774` 是 C 类、爬虫范围外、不在索引；`9,563` 是 `body_len<50`、被 `/search` 的 `body_len>=50` 过滤；`590` 才是抽取空正文。
  2. H38-A 的 8 条只覆盖已答答案内部要点漏写，不含 refused 与段落未进 top-5 的排序损失。
  3. H57-02 的 `/search` top-5 第 3/4 条已含教师方向，失败是 chunk boundary；H57-03 当时已 answered。
  4. H32 当前异常 8 条，5 条为超语料负例，可优化仅 H32-008/015/048。
  5. `/ask` 去重 `ASK_DEDUPE_JACCARD=0.8`（simhash ≤10），`/search` 才是 `0.95`（simhash 相同）。
- 未改：server `3d4a4461…`、index `1faf72a2…`、VERSION `h51-20261128`、`entity_tree.json`、索引/sidecar/prompt/judge。
- 复跑：`cd rag/current && sha256sum -c SHA256SUMS`。
- 状态：WSL 可关；第二阶段从「扩评测集 ≥100」起步。
- 补记：`rag/h6/report_data_card.md` 更新后未重算清单，已于收口后补上；`rag/h6/SHA256SUMS` 第 4 行 `49b1a35f→56f95745`。全仓复验 73 份清单 / 635 条有效全过，代码与静态页零改动。
