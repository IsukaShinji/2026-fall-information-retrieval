# H26 报告：短 query top-5 内容核查与条件调参
结论：H25 第 2–4 名确属无关（清末女子师范、社会学文献），按给定值调整 content 无单位 `0.65`、同院 `0.75`、list 无单位 `0.8`；top-5 变为目标 + 3 条艺术学院内容，但日语系仍第 4，未达“≥5 名之后”。
- `/search` 1：`东方女子学堂招生简章`，content，exact，`55.67`，目标。
- `/search` 2：`徐悲鸿艺术学院开办首届“优雅女子学堂”`，content，same_root，`13.50`，艺术学院相关。
- `/search` 3：`优雅女子学堂举行2008春季开学典礼`，content，same_root，`13.01`，艺术学院相关。
- `/search` 4：`日语系_中国人民大学外国语学院`，list，other_root，`12.59`，外国语教师页，无关。
- `/search` 5：`曲江尔雅女子游学院揭牌`，content，same_root，`12.48`，艺术学院共建项目，相关。
- `/ask`：answered；目标 2 段 → 清史 3–4 → 徐悲鸿 5；清史不再占据第 2–3。
- 失败原样：日语系 `12.588` 仍高于曲江 `12.478`，差 `0.11`；按给定 `list other=0.75` 无法压到 5 名后，未再调系数凑数；清史 7、相声 6、企业家 9/10。
- 回归：dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`；demo `8/8`。
- demo 首轮 test-010 judge `67.36 s` 走 `degraded/verification_unavailable`，复跑 `8/8 PASS`、状态差异 0；记为 judge 尾部，不是排序回退。
- 小修：`rag/h25/demo_final.md` 的 Reproduction 改为 `~/search3_venv/bin/python -B rag/h25/h25_demo.py`。
- 哈希/同步：current 7/7；server `13b09584…`，app/server 同哈希；含 h26 后全仓 61 份 543 条 `543/543`（注释 1）。
- 复跑：`~/search3_venv/bin/python -B rag/h26/h26_probe.py`；`h26_eval.py`；`h26_time_cases.py`；`h26_f0_check.py`；`h26_demo.py`（需 8765/8766）。
- 红线：未改时间 ×0.8、实体冲突 ×0.8、current 阈值、排序公式、prompt/judge/索引/sidecar；未读 test/HTML。
