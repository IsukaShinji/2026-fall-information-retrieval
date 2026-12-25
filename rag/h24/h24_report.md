# H24 报告：实体树与归属分级降权
结论：分级因子已生效；`/ask` 前 2 条为目标 art 简章两段，`/search` 目标 rank 1，但完整 top-5 仍被 list_page 占据，“前 2 为 art 简章”的强口径未达成。
- 实体树：15 个学院/研究所、103 个节点；`exact=1.0 / same-root=0.7 / other-root=0.6 / no-unit=0.9`，仅 ≤16 字短 query 且 content_page。
- 解析：`东方女子学堂招生简章`（10 字）→ root=艺术学院、node=东方女子学堂；top-50 中 exact 1、same-root 5、other-root 26、no-unit 12。
- `/ask` top-5：目标简章 2 段 → 清史 2 段 → 企业家学堂 1 段；清史降至 3–4，新闻学院未入 top-5。
- `/search` top-5：目标 55.67 → 日语系 16.78（list）→ 清史研究 15.16（list）→ 相声讲座 14.51（list）→ 企业家学堂 14.50（list）。
- 分数变化：清史内容 `20.50→12.30`（×0.6）；徐悲鸿 `18.00→12.60`（×0.7，未等权）；目标保持 `55.67`。
- 失败原样：list_page 不在降权范围，清史/日语 list 页因此升至 2–3；“前 2 为 art 简章”未满足。
- 回归：dev doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`；demo `8/8` 且状态差异 0。
- 复跑：`~/search3_venv/bin/python rag/h24/h24_eval.py`；`h24_time_cases.py`；`h24_f0_check.py`；`h24_phrase.py`；`h24_demo.py`（需 8765/8766）。
- 接口：`/search` 已返回 `entity_tree_changed/entity_tree_reordered/entity_tree_meta`；本次实测 took `193.222 ms`、200。
- 红线：未改时间 ×0.8、实体冲突 ×0.8、current 阈值、prompt/judge/索引/sidecar；未读 test/HTML。
