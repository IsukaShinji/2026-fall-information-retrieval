# H5g 报告（2026-11-24）
**结论**：PASS；`/ask` 改走 `fast_query+Q.search` 后 top-50 与 H5f 20/20 一致，日期批量取数、诊断清零、正 BM25 防反转均已落地，非 test 评测全绿。
- `/ask` 检索：`retrieve_for_ask` 使用与 `/search` 同一 FTS 路径；同 query 的 top-50 sha1 `20/20` 逐条一致，无差异。
- 日期批量：`/search` 结果与 `/ask` citations 均改用单连接 `IN (...)` 批量读取，保留 LRU 5000；缺失日期返回四个 null 字段，不抛异常。
- 护栏：visible 早退清零 `downweighted`，无 `downweighted>0 && changed=false`；正 BM25 用 `/factor`（`+1.0→1.25`、`-1.0→-0.8`）。
- 计划缓存：新增查询表达式 LRU 2000（仅缓存 `fast_query` 结果），不缓存召回或排序，top-50 已验证不变。
- 回归：单测 `25/25`；dev doc17 `14/17`、hit_all `11/17`、MRR `0.5294`；all18 `14/18、11/18、0.5`；F0 四题一致。
- 时间专项：10 条 top-5 与 H5f 完全一致；F0 单查询 p95 最大 `418.77 ms`，time-7 p95 `433.26 ms`，无单条超线。
- 压测：20 query × 30 轮，warmup 3；overall `p50 326.76 ms / p95 401.85 ms / max 486.39 ms`，超 500 ms `0/600`。
- eval.sh：`bash rag/current/eval.sh --skip-e2a --out-dir rag/h5g/h5g_eval_out`；`48/48` 检查通过，doc `113/73`、段落 18 条、E1b 全绿，明示 `E2a skipped: test frozen`。
- 未改：×0.8、current `<2020`、时间语义、排序公式、prompt/judge/索引/sidecar/前端；未读 `queries_test.jsonl`。
- 双份哈希：`rag/current/server.py` 与运行副本同为 `287769e7…`；`current/SHA256SUMS` 与 `g1/SHA256SUMS` 已重算。
- 复现：`~/search3_venv/bin/python rag/h5g/h5g_top50.py --mode verify`；`~/search3_venv/bin/python rag/h5g/h5g_bench.py --port 8765 --rounds 30 --warmup 3`。
- 复现续：`~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5g/h5g_dev_eval.json`；`~/search3_venv/bin/python rag/h5g/h5g_time_cases.py`。
- 失败：无；8765 已关闭，E2a 按冻结口径未跑。
