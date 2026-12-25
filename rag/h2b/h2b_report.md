# H2b 报告（2026-11-24）
复用 rag/h2/ 输出路径并覆写，原始 H2 JSON 无备份。
**结论**：主门 PASS；case 1 两条 `2022-09-19`、标题“2023年”文档在 `/ask`/`/search` 均列 1–2；dev doc17 仍 14/17、MRR 0.5294；F0 非时间查询逐项一致；`/search` overall p95 `474.31 ms`（p50 `317.63 ms`）。
- 规则：explicit 先按 title 年份精确命中 `intent.years`，无精确命中再接受 `±1`；命中即 in_window、不降权；否则按 pub_date。`0.8`、recency `<2020`、今年/最新均未改。
- 审计修复：降权单位改为 top-50 文档全部段落（消除第 51 段反超）；`/search` 改文档 BM25×因子（score/rank 单调，20/20）；`page_class` 全局 LRU 5000 + 批量查 para/date；未来年护栏使 2027/2030 不重排。
- dev：baseline `14/17、11/17、0.5147`；H2b `14/17、11/17、0.5294`；all18 `14/18、11/18、0.4861→0.5`；失败仍 `004/011/013`（+018）。
- case1：`f1b61943` / `dd8ce907`，`pub_date=2022-09-19`，标题“2023年”，`ask_rank=1/2`、`search_rank=1/2`。
- 时间专项：`/ask` 9/10 与 H2 完全一致，case 6（2027）因未来年护栏回退基线；`/search` 因移除段落最高分重排，case 2/3/8/9 年份序列变化，属审计#2 根因修复，逐条见 `h2b_eval.json`。
- 时延：20 查询×30 轮，overall p50 `317.63 ms` / p95 `474.31 ms`（f0 `488.62` / time `439.44`），max `778.08 ms`；3 条单查询 p95 超 500 ms（time-7 `637.92`、dev-005 `625.47`、dev-002 `513.98`）；未加查询结果缓存。
- 未核验：`/ask` LLM 端到端（无 key，10/10 返回 503）；`±1` 目标年/邻近年同权、current/relative 偏弱、`2026届`/`19xx`、`page_class` 定义属 H2c。
- 复现：`$PY rag/h2/h2_eval.py`；`$PY rag/h2/h2_time_cases.py`；8765 起服后 `$PY rag/h2b/h2b_bench.py`；`$PY rag/h2b/h2b_summarize.py`。
- 产物：`rag/h2b/{h2b_report.md,h2b_eval.json,h2b_bench.json,h2b_bench.py,h2b_summarize.py}`；`rag/current/` 与运行副本已重冻结。
