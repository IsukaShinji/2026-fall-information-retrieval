# H37 报告：15 条 answered 覆盖缺口归因
结论：13 条 partial/low 全部为生成缺口；20/20 个缺失点证据都已在 5 条 citation 中。
- 15 条 answered：key_points `45`；term covered `26`；judge covered `25`；full `2` / partial `6` / low `7`。
- 三类：生成 `13` 条（100%）、检索 `0` 条（0%）、语料 `0` 条（0%）；20 个缺失点均为 `generation_gap`。
- dev-002 `2/3` partial 生成：复试过程安排；dev-005 `1/3` low 生成：报到抽签、复试过程安排。
- dev-006 `1/3` low 生成：逾期材料不受理、具体报送方式；dev-007 `1/3` low 生成：全体考生顺利、研究生院附件。
- dev-008 `1/3` low 生成：中期报告、作品提交；dev-009 `1/3` low 生成：候场地点立德楼 910、面试名单。
- dev-010 `2/3` partial 生成：大量专题训练；dev-012 `1/3` low 生成：跨学科方法课、批评与实践。
- dev-014 `1/3` low 生成：质的研究方法、教育调查实验；dev-015 `2/3` partial 生成：复试办法及要求。
- dev-016 `2/3` partial 生成：图灵实验班训练；dev-017 `2/3` partial 生成：会员 60 日观察期。
- dev-018 `2/3` partial 生成：学位考试要求与评卷标准。
- 证据：缺失点 citation 关键词重合 19/20 为 100%，dev-018 为 66.7%；逐点段落见 JSON。
下一步：生成缺口 ≥5 条 → H38 改 prompt 逐点作答（需 A/B）。
复跑：`~/search3_venv/bin/python -B rag/e1/e1b_run.py --recompute-from-jsonl`；`~/search3_venv/bin/python -B rag/answer/h37_gap.py`
