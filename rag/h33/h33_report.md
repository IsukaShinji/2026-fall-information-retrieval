# H33 报告：list_page 时间降权减半与空标题过滤
结论：两条边界均改善；dev `14/17`、MRR `0.5343`、F0 `4/4`、demo `8/8`，未改实体树系数/排序公式/prompt/judge/索引/sidecar。
- list_page 时间：新增 `TIME_LIST_FACTOR=0.9`；仅 `explicit` 或 `recency=true`、有效日期且 `<2020` 时生效；精确命中年份、无日期、suspect_future 不罚。content_page 仍为 `0.8`。
- H32-021：`list_docs=20`、`list_downweighted=2`；top-1 由“课程资源_历史学院”2012 list_page 变为“2024-2025学年秋季学期选课预通知”2024 list_page，历史学院不再居首。
- H32-035：1 条空标题后置为第 5 条“无标题”；`/search` top-5 无空字符串，`/ask` 来源中 2 条标记“无标题”，不再出现空白卡片。
- 展示规则：`/search` 的 `rank` 与 `/ask` 的 citation `n` 在空标题后置后重编号，证据集合不删；过滤后不足 5 条时保留原顺序补足。
- 回归：dev doc17 hit_any `14/17`、hit_all `11/17`、MRR `0.5343`；all18 `14/18`、`11/18`、`0.5046`；F0 `4/4`；demo 8 条全终态且状态差异 0。
- 时间专项：10/10 均产出；case 2/4/7 发生 list_page 预期变化（case2 即 H32-021，case4 移除 2018 list_page，case7 第 5 位 2019→2020），其余 7 条与 H5e 一致。
- 已知边界：H32-008 公告聚合页仍被误判为 `content_page`；H32-048 去泛词后只剩单中心词并发生漂移；两项只记录，不修。
- 产物：`rag/h33/{h33_cases.json,h33_cases.py,h33_dev_eval.json,h33_time_cases.json,h33_f0_check.json,h33_eval.py,h33_demo.py,demo_final.json,demo_final.md}`。
- 复跑：`~/search3_venv/bin/python -B rag/h33/h33_eval.py`；起 8765/8766 后运行 `h33_cases.py` 与 `h33_demo.py`。
- 红线：未改实体树 `0.75/0.6/0.65`、时间 `0.8`、current `<2020`、排序公式、prompt/judge/索引/sidecar；未读 test/HTML。
