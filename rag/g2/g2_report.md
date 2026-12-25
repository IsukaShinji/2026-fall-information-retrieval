# G2 报告 — 成品验收 + 代码归位

结论：8/8 演示符合预期、0 MISMATCH；`current/` 可独立起服务；未写报告、未打包、未删历史目录。
- A 实测（8765，v1）：dev-001/018/test-007/test-010 = answered；dev-019/024/004 = refused；8766 坏 base_url = degraded；HTTP 全 200，citations 均 5，took_ms 1,584–14,248。
- badge：test-007 实页 CDP 5/5 来源卡显示“信息为 5/12 年前，可能已过期”，状态“已回答 · 5 条证据”；证据在 `rag/g2/evidence/`。
- B 归位：`rag/current/{server.py,static/index.html,run.sh,eval.sh,MANIFEST.md,SHA256SUMS}`；run.sh 默认 `~/search3_work/rag/app/server.py`，`RAG_SERVER` 可覆盖；eval.sh 转调 `rag/eval.sh`（→ `g1/g1_eval.py`）。
- 验证：新 shell 用 `current/run.sh` 在 8767 起服务，`/health` doc_count=544,615、prompt_version=v1，`/` 与 `/search` 正常；测试后关闭。
- C 文档：`README.md` 首段改为“运行入口：rag/current/；历史快照：d0/d1/e1/e2/f0/f1/g1”。
- 口径偏离（已记录）：① `current/static/index.html` 取 **f1 版**（`d955167f…`，含过期 badge）而非常指令的 f0 版——f0 无 badge，取 f0 会使 demo 第 3 条失效；② `g1/SHA256SUMS` 仅更新 `README.md` 一行（C 要求改首段），其余 12 项与 d0–f1 的 sums 未动。
- 完整性：`server.py` 项目/运行副本同为 `b34556f8…`；doc/para 索引 mtime 未变；`queries_*`、E1b/E2a JSONL 哈希未变；8766 关闭、8765 v1 正常；无 `.tmp` 残留。
- 重跑：`bash rag/current/run.sh`（8766 加 `RAG_LLM_BASE_URL=http://127.0.0.1:9`）→ `~/search3_venv/bin/python rag/g2/g2_demo_run.py`。
