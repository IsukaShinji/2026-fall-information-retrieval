# H25 报告：list_page 参与实体树降权
结论：list_page 已按减半系数参与；清史/日语/企业家降至 8/6/18；但“目标简章 ≥2 条”未达成——全库标题含“东方女子学堂”的文档只有 1 条。
- 系数：content `exact 1.0 / 同院 0.7 / 其他 0.6 / 无单位 0.9`；list `1.0 / 0.85 / 0.75 / 0.95`；仅 ≤16 字短 query。
- 解析：`东方女子学堂招生简章` → root=艺术学院、node=东方女子学堂；top-50 exact 1、同院 6（content 5 + list 1）、其他 31（26+5）、无单位 12（12+0）。
- `/search` top-5：目标 `55.67` → 无单位学术页 `13.16` → 无单位 `13.06` → 无单位 `12.67` → 徐悲鸿 `12.60`；清史 8、日语 6、企业家 18/19。
- 失败原样：无单位 content `×0.9` 高于同院 `×0.7`，故 2–4 名为无单位页；语料无第二条“东方女子学堂”简章，`目标简章 ≥2` 无法由排序达成。
- `/ask` top-5：目标 2 段 → 清史 2 段 → 推荐阅读 1 段；清史在 3–4，未进前 2。
- 回归：dev doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`；demo `8/8`、状态差异 0。
- 接口：短 query `/search` `185.03 ms`、200；`entity_tree_changed/reordered=true`；`/ask` 与 H24 同量级。
- 复跑：`~/search3_venv/bin/python -B rag/h25/h25_eval.py`；`h25_time_cases.py`；`h25_f0_check.py`；`h25_phrase.py`；`h25_demo.py`（需 8765/8766）。
- 口径：15 个父单位 / 70 个去重节点 / 103 条词项；list_page 由“豁免”改为“减半降权”。
- 哈希/同步：全仓 60 份 531 条 `531/531`（注释 1）；current 7/7；app `server.py 576f05d4…`、`entity_tree.json 1eec0e77…` 与 current 一致；`~/search3_work/rag/current` 不存在，按项目 current 校验。
- 红线：未改时间 ×0.8、实体冲突 ×0.8、current 阈值、排序公式、prompt/judge/索引/sidecar；未读 test/HTML。
