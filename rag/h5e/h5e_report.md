# H5e 报告（2026-11-24）
**结论**：PASS；24/24 构造用例通过，dev doc17 保持 `14/17`、MRR `0.5294`，时间专项 10 条 top-5 与 H5d 完全一致，F0 四题逐项一致。
- 区间交集：`lower<=upper` 时只降 `year<lower` 或 `year>upper`；`2020年以后至2023年以前` 仅降 2019/2024，2020/2023 不降；`upper<lower` 保持并集。
- 届别：`TITLE_YEAR_RE` 支持 `年|届`，并从量词排除表移除“届”；`2026届推免` 命中标题“2026届推免通知”。
- since+recency：`year>=lower` 的文档进入 guard；`2018年以后最新` 的 2019 文档不再被 `<2020` 规则降权，2017 文档仍降。
- 混用解析：`2015年以前2022年的变化` 的 `years=[2022]`，2015 只保留为 upper；explicit 原窗口之后叠加日期边界过滤。
- 首年带年：`TIME_RANGE_RE`/`TITLE_RANGE_RE` 第一年允许 `年` 后缀；`2020年—2023年选课` 展开四年且 `is_range=True`。
- dev：baseline `14/17, 11/17, 0.5147`；H5e `14/17, 11/17, 0.5294`；all18 `14/18, 11/18, 0.5`；失败仍 004/011/013（+018）。
- 时间专项：10/10 top-5 与 H5d 相同；case5 `[2018,2018,2021,2025,2025]`，case6 `future_guard=true/changed=false`。
- F0：001/006/008/024 的 rank/sha1/score 全部一致；dev 18 条逐查询结果与 H5d 相同。
- 中途一次 `UnboundLocalError`（explicit 分支缺少局部 upper/lower）已修；最终无失败。
- 未改：×0.8、current `<2020`、排序公式、prompt/judge/索引/JSONL；未读 test/HTML。
- 复现：`~/search3_venv/bin/python rag/h5e/h5e_unit.py`；`~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5e/h5e_dev_eval.json`。
- 复现续：`~/search3_venv/bin/python rag/h5e/h5e_time_cases.py`；`~/search3_venv/bin/python rag/h5e/h5e_f0_check.py`。
