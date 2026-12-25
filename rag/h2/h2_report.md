# H2 报告（2026-11-24）
本目录 JSON 于 18:49 被 H2b 覆写，本报告数字为 H2 当时结果；最新以 rag/h2b/h2b_eval.json 为准。
**结论**：H2 PASS；intent 解析 10/10，dev doc17 仍 14/17，MRR 0.5147→0.5294；非时间查询与 F0 一致；未读 test/HTML，未改 prompt/judge/索引/JSONL。
- 实现：`server.py` v `h2-20261124`；`parse_time_intent` 纯正则/词典；top-50 段落 ×0.8；`list_page`、无日期、`suspect_future` 不降权；historical/none 不动。
- 修复：`/search` 的 `with_final` 行是 8 元组，原 `rerank_search_docs` 按 7 元组解包会静默回退；改为 `row[:7]`，响应补 `time_intent/time_changed/time_reordered/time_meta`。
- dev 门：doc17 `hit_any 14/17`、`hit_all 11/17`、`MRR 0.5294`（C1 0.5147）；all18 `14/18、11/18、0.5`（C1 0.4861）；失败 `004/011/013`（+018）；变化 `002/003/004/005/009/011`，重排 `003/004`。
- F0：`001/006/008/024` 非时间查询 rank/sha1/score 逐项一致；`007/019` explicit 但规则未触发也一致；10/10 结果带日期四字段。
- 时间专项：2023 `2026×3/2025×2→2022×2/2024×3`；2013-14 `2012/2024×2/2022/2023→2013×2/2016/2022/2012`；2022 `2019/2020/2023/2022/2021→2023/2022/2021/2019/2020`；目前 `2012/2015/2018/2016×2→2024/None×2/2012/2015`；今年 `2020/2024/2026/2017/2014→2020/2026/2024/2018×2`；最新 `2021/None×2/2021/2026→2021/None×2/2026/2021`；全 10 条见 `h2_tables.md`。
- 边界：`最新` 只罚 <2020，2021 页仍可居首；`今年` 的 2020 页 ×0.8 后仍第一；2019 `in_window=0` 触发保护；`2020以前/历年` 按约定不降权。
- 2027：sidecar 仅 2 条 2027 日期且均 `suspect_future`；top-5 无 2027 发布日；有 2026 年相关页，不触发 `no_evidence`；无 LLM key 时 `/ask` 返回 503，生成式拒答未核验。
- 复现：`~/search3_venv/bin/python rag/h2/h2_eval.py`；`~/search3_venv/bin/python rag/h2/h2_time_cases.py`；8765 起服后 `~/search3_venv/bin/python rag/h2/h2_verify_api.py`。
- 产物：`h2_report.md`、`h2_tables.md`、`h2_dev_eval.json`、`h2_time_cases.json`、`h2_api_check.json`、3 个脚本；`current/` 与运行副本已同步并重算 SHA256。
- **H2b 复核（2026-11-24）**：case 1 两条 `2022-09-19`/标题“2023年”文档列 1–2；dev 仍 `14/17`、MRR `0.5294`；`/ask` 9/10 与本文一致，`/search` 改为文档 BM25×因子，最新序列见 `rag/h2b/h2b_eval.json`。
