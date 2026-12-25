# H5b 报告（2026-11-24）
**结论**：PASS；8/8 构造用例通过，dev doc17 仍 `14/17`、MRR `0.5294`；case5/case6 改善，其余 8 条时间专项 top-5 不变；001/006/008/024 与 F0 逐项一致。
- 学年区间：`TIME_RANGE_RE` 支持 19xx/20xx，按 `[start,end]` 展开（≤5 年补中间年，超过只留端点）；`2020-2023年度`→`[2020,2021,2022,2023]`，`2026—2027学年` 规范年 `2026`。
- 标题区间：`2026—2027学年` 和裸区间 `2026-2027秋季学期` 都按区间处理；单点 `2027年` 只比 start，不再命中 end，`future_guard=true`。
- 边界语义：`2020年以前/之前/及以前`→`historical_upper`，只降权 `year>2020`；`2020年以后/之后/起`→`since`，只降权 `year<2020`；目标侧 in_window 不动。
- recency：`<2020` 降权跳过 `year ∈ intent.years`；`2018年最新修订` 的 2018 文档不降权。
- 年份覆盖：`TITLE_YEAR_RE` 扩到 `(19|20)\d{2}`；`1999年` 标题可命中。
- case5：`/ask` top1 `2021→2018`，`/search` top1 `2021→2018`；intent `explicit→historical_upper`，2018 证据不再被降权。
- case6：`future_guard=true`、`changed=false`；ask top5 `[2026,2009,2009,2022,2022]`，search top5 `[2026,2022,2022,2009,2023]`，无 2027 证据被错误提权。
- 其余 8 条：`comparison_to_h5a.other_8_unchanged=true`，ask/search top-5 逐项相同。
- 未改：×0.8、current `<2020` 阈值、排序公式、prompt/judge/索引/JSONL；未读 test/HTML。
- 单测：`~/search3_venv/bin/python rag/h5b/h5b_unit.py`；dev：`~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5b/h5b_dev_eval.json`。
- 时间专项：`~/search3_venv/bin/python rag/h5b/h5b_time_cases.py`；F0：`~/search3_venv/bin/python rag/h5b/h5b_f0_check.py`。
- 哈希：`bash -c 'cd rag/h5b && sha256sum -c SHA256SUMS'`；`current/` 5/5 通过，运行副本与 `current/server.py` 同哈希 `7e832f8a…`。
- 失败：无。
