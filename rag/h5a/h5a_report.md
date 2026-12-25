# H5a 报告（2026-11-24）
**结论**：PASS；6/6 构造用例通过，dev doc17 仍 `14/17`、MRR `0.5294`；001/006/008/024 的 rank/sha1/score 与 F0 逐项一致；未读 test/HTML，未改 ×0.8、current 阈值、排序公式、prompt、judge、索引或 JSONL。
- 标题年份：`TITLE_YEAR_RE` 加数字边界并覆盖 `年/届`；`62512023`、`202301`、`20240元` 均不产出年份。
- 解析优先级：explicit > relative > current > historical；`2020年以前` 现为 explicit，`历年/往年/以往/过去几年/历史上/更早/早于` 才走 historical。
- 补齐：`2025-2026年度`、`2026届`、`1999年` 可解析；explicit 带 `最新/目前` 时同时启用 current 降权；2027 无日期/标题命中时 future guard 保持空 factors，有 title 命中则 in_window。
- 其它修复：`page_class` 改为 `total>=500 and (count>=2 or total>=800)`；日期年份读取先 `[:4].isdigit()`，非法值按无日期处理且不抛异常。
- dev 回归：all18 `14/18、hit_all 11/18、MRR 0.4861→0.5`；doc17 `14/17、11/17、MRR 0.5147→0.5294`；失败仍 `004/011/013`（+018）。
- 时间专项：10 条 top1 不变差；case5 `2020年以前` 由 historical→explicit，`/ask` top1 仍 2021、`/search` top1 `2023→2021`；case6 标题“2026—2027学年”命中 2027，按规则不触发 future guard，top1 仍 2026。
- 单测：`~/search3_venv/bin/python rag/h5a/h5a_unit.py`（`required_6=6`，另含标题、page_class、future guard、日期防御检查）。
- dev 门：`~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5a/h5a_dev_eval.json`。
- 时间专项：`~/search3_venv/bin/python rag/h5a/h5a_time_cases.py`；F0 对齐：`~/search3_venv/bin/python rag/h5a/h5a_f0_check.py`。
- 哈希：`bash -c 'cd rag/h5a && sha256sum -c SHA256SUMS'`；`current/` 5/5 通过，运行副本 `~/search3_work/rag/app/server.py` 与 `current/server.py` 同哈希。
- 失败：无。
