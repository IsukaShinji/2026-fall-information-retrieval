# H5d 报告（2026-11-24）
**结论**：PASS；19/19 构造用例通过，dev doc17 保持 `14/17`、MRR `0.5294`；时间专项 10 条 top-5 与 H5c 完全一致，F0 四题逐项一致。
- 标题匹配：单点年份与查询 `years` 取交集，区间只认 start；`2020-2023年度` 命中标题“2021年”，`2027年` 不命中“2026—2027学年”。
- 上下界：多个 upper 取 max、lower 取 min；`2020年以前和2023年以后` 仅降 2021–2022，2018/2024 不降；`2020年以后最新` 为 `since+recency`。
- 查询区间：必须带 `年/学年/年度` 或学期类上下文；`奖学金2000-2025元`、`2010-2015名`、`文件2020-2021号` 不解析为年份。
- 标题裸年：排除 `元/名/人/号/室/页/条/米/分/届`；`2024元/2010室/2025号/2026届` 不命中，`1998年/2035` 仍命中。
- 时间专项：10/10 top-5 与 H5c 相同；case5 `[2018,2018,2021,2025,2025]`，case6 `future_guard=true/changed=false`。
- dev：baseline `14/17, 11/17, 0.5147`；H5d `14/17, 11/17, 0.5294`；all18 `14/18, 11/18, 0.5`；失败仍 004/011/013（+018）。
- 单测夹具说明：旧的 `2027-2028学年` 用例只保留标题 start=2026 的文档，按 H5d 的区间 start 规则应触发 future guard。
- 未改：×0.8、current `<2020`、排序公式、prompt/judge/索引/JSONL；未读 test/HTML。
- 复现：`~/search3_venv/bin/python rag/h5d/h5d_unit.py`；`~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5d/h5d_dev_eval.json`。
- 复现续：`~/search3_venv/bin/python rag/h5d/h5d_time_cases.py`；`~/search3_venv/bin/python rag/h5d/h5d_f0_check.py`。
- 失败：无。
