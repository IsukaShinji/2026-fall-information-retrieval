# H5c 报告（2026-11-24）
**结论**：PASS；13/13 构造用例通过，dev doc17 保持 `14/17`、MRR `0.5294`；时间专项 10 条 top-5 与 H5b 逐项一致，case5/case6 保持；001/006/008/024 与 F0 一致。
- 裸年区间：`TIME_RANGE_RE` 后缀可选；`2020-2023年选课` 正确展开 `[2020,2021,2022,2023]`，超过 5 年仍只留端点。
- 区间规范名：range 查询只与标题区间 start 比较；`2027-2028学年` 不再被 `2026—2027学年` 的 end 命中，`future_guard=true`、`changed=false`。
- recency：guard 扩为 `intent.years ∪ window ∪ title_hits 文档`；`2018年最新修订` 的 2019 发布文档不再被 `<2020` 降权。
- 多表达：`2020年以前和2023年以后` 同时记录 `upper=2020`、`lower=2023`；`去年以前` 归 `historical_upper/upper=2025`，不归 current；所有分支统一返回 8 个键。
- 标题年份：20xx 限 2000–2035，19xx 需“年”后缀；`1901`、`1998`、`2036`、`20240元` 不命中，`1998年`/`2035` 命中。
- 时间专项：case5 ask/search top5 仍为 `[2018,2018,2021,2025,2025]` / `[2018,None,None,None,None]`；case6 `future_guard=true`，ask top5 保持。
- 未改：×0.8、current `<2020`、排序公式、prompt/judge/索引/JSONL；未读 test/HTML。
- 单测：`~/search3_venv/bin/python rag/h5c/h5c_unit.py`；dev：`~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5c/h5c_dev_eval.json`。
- 时间专项：`~/search3_venv/bin/python rag/h5c/h5c_time_cases.py`；F0：`~/search3_venv/bin/python rag/h5c/h5c_f0_check.py`。
- 哈希：`bash -c 'cd rag/h5c && sha256sum -c SHA256SUMS'`；`current/` 5/5 通过，运行副本与 `current/server.py` 同哈希 `8c122b1f…`。
- 失败：无。
