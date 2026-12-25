# H63 报告（2026-11-29）
结论：关键项通过；全仓实际为 `635/635`（H44 解绑后口径）。`h62_dev` 在 source 环境后 `judge_covered=22/51`，17 条 answered 均有覆盖项；demo 预热/标题/复现命令已修；8 份文档同步；调试件清零。
- h62_dev：`RAG_LLM_API_KEY/BASE_URL/MODEL` 与 judge 回退均在 source 后的同一 shell 生效；answered `17/18`、support `1.0`。本轮 coverage 复跑 support 1.0（62–63 claims，随生成波动）。
- h62_demo：预热改用 `case[5]` 真实 query；`demo_final.md` 标题 `# H62 demo final`、复现命令 `-B rag/answer/h62_demo.py`。首轮 test-010 judge 尾部 degraded（55.8s），同哈希复跑 `PASS 8/8`、状态差异 0。
- h61 声明：确认 `h61_time_cases.json` 被覆写；10 条 top5 sha1 与 `h62_time_cases.json` 差异 `0/10`。
- 文档：STOP/NEXT/README/EVIDENCE/SUBMIT/交接/任务板块/13-期末均含 server `3d4a4461…`、邻段 `500`、answered `17/18`、support 1.0（62–63 claims，随生成波动）、p95 `287.74 ms`。
- 清理：删除 3 个 H62 调试件；全仓 `__pycache__=0`。
- 哈希：`rag/h6/SHA256SUMS` 因 demo 脚本修正重算；`current 7/7`。全仓口径见 `rag/EVIDENCE.md`（rag 交付 635 条；不新建 answer 清单）。
- 未改检索/排序/系数/prompt/judge prompt/索引/sidecar。
- h62_demo/demo_final.json 未写 server_sha256，哈希以本报告与 h62_report 的 3d4a4461 为准。
