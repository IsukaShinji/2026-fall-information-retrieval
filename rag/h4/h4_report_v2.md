# H4.1 报告（2026-11-24）
**结论**：`/ask` 已回传 `time_intent/time_changed/time_reordered/time_meta`，未改排序/评分/prompt；5/5 有终态且 HTTP 200；case6 为 refused，`future_query_answered=false`。
| qid | status/reason | cites | pub_dates → years | claims | gen/judge/total ms | intent/changed/reordered |
|---|---|---|---|---|---|---|
| dev-003 | answered / null | 5 | 2023-06-06, 2022-05-07, 2021-05-13, 2019-05-13, 2020-06-04 → 2023, 2022, 2021, 2019, 2020 | 4 | 2115.497 / 3994.421 / 7300.753 | explicit / T / T |
| case1 | answered / null | 5 | 2022-09-19 ×2, 2024-09-26 ×3 → 2022, 2022, 2024, 2024, 2024 | 2 | 2750.218 / 3518.251 / 7113.374 | explicit / T / T |
| case4 | answered / null | 5 | 2020-07-06 ×2, 2026-03-18 ×2, 2024-03-22 → 2020, 2020, 2026, 2026, 2024 | 3 | 2181.936 / 5590.332 / 8580.253 | relative / T / T |
| case6 | refused / generator_insufficient | 5 | 2026-07-22, 2009-04-08 ×2, 2022-09-23 ×2 → 2026, 2009, 2009, 2022, 2022 | 0 | 1387.234 / 0 / 1876.06 | explicit / F / F |
| case9 | answered / null | 5 | 2024-02-26, null, null, 2024-02-26, 2012-12-09 → 2024, null, null, 2024, 2012 | 5 | 3657.034 / 2902.18 / 7113.831 | current / T / T |
- case6：answer 为空、`answer_mentions_2026=false`，citations 有 1 条 2026 页但未据此作答；`future_query_answered=false`，本轮不加未来年硬拒答规则。
- 冷态 `/search`（新进程首条，test-007）：200、10 条、首条 `2021-09-06`；`build 1332.882 ms / search 448.161 ms / snippet 19.959 ms`，`time_rerank 0.001 ms`。
- test-007 badge 细分：4 条“信息为 5 年前” + 1 条“信息为 12 年前”；test-011 边界：单次 64.8 s degraded，judge 60.67 s，贴近 60 s 超时，不能视为超时修复。
- 冻结：`current/server.py` 与运行副本均为 `d8b27342…`，`current/SHA256SUMS` 已重算；未改 scorer/prompt/索引/sidecar；8765 已关闭。
- 产物：`h4_run.py`、`h4_5cases.json`、`h4_smoke.json`、`h4_report.md`、`h4_report_v2.md`、`SHA256SUMS`；单条复现：`python3 rag/h4/h4_run.py --qid dev-003 --query '中国人民大学高瓴人工智能学院2022年优秀大学生夏令营的申请条件是什么？'`。
