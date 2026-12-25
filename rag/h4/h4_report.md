# H4 报告（2026-11-24）
**结论**：6/6 有终态、6/6 HTTP 200、无 5xx；test-007 首条 `2021-09-06`，实机 badge 显示“5 年前”；同进程 `/search` 200；日志无 key/Bearer。
| qid | status/reason | cites | first_pub_date | claims | generation/judge/total ms | 与 v1 差异 |
|---|---|---|---|---|---|---|
| dev-001 | answered / null | 5 | null | 3 | 3262.116 / 4789.689 / 9640.037 | 仅时延（v1 6883.0） |
| dev-018 | answered / null | 5 | null | 7 | 5073.575 / 9859.638 / 15302.335 | claims 8→7；时延（v1 16563.4） |
| dev-004 | refused / generator_insufficient | 5 | 2026-03-18 | 0 | 989.735 / 0 / 2352.441 | 状态同；时延（v1 2460.4） |
| dev-019 | refused / generator_insufficient | 5 | 2018-09-01 | 0 | 806.976 / 0 / 1656.606 | 状态同；时延（v1 2060.3） |
| test-007 | answered / null | 5 | 2021-09-06 | 1 | 1167.295 / 2911.272 / 5715.891 | 仅时延（v1 4422.3） |
| test-011 | degraded / verification_unavailable | 5 | 2022-02-21 | 5 | 3029.31 / 60673.849 / 64836.408 | v1 60 s 超时无响应；现 5 cites/5 claims，judge 60.67 s 贴近超时边界，未修复、未改超时 |
- `/search`：200，10 条，`took_ms=1435.149`，全部带四个日期字段；首条 `2021-09-06`。
- `badge`：headless Edge 实机 DOM，“已回答 · 5 条证据”，首条 `2021 年`；5/5 stale = 4 条“信息为 5 年前” + 1 条“信息为 12 年前”。
- 日志：15 个文件、505,861 B，key/Bearer 命中 0；运行副本与 `rag/current/` 哈希均保持 `e40325b4…` / `035fbce7…`。
- 产物：`rag/h4/h4_smoke.json`（含每步复现命令）；8765 测完已关闭。
