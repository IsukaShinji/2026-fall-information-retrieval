# I 阶段 I0 前置：扩评测集（已确认，历史报告）

结论：已生成 100 条冻结候选集；检索/排序/切块/prompt 零改动，test 未读。
规模：100 = 80 可答 + 20 应拒答；80 条可答均有人工核验 gold 段落，共 86 段。
分层：招生报名 20 / 课程培养 20 / 时间通知 20 / 超语料 20 / 复合长句 20。
与 dev：题面 exact 0/100，4-gram Jaccard≥0.50 为 0；同 gold 页但不同事实 24 条（18 个 URL）。
与 H62 sample50：题面 exact 0/100，≥0.50 为 0；新集内部 ≥0.60 为 0 对。
校验：100 个唯一 qid；20 条拒答 gold 全空；86 个 gold para 均存在且引文包含。
集子：`rag/answer/p2_evalset.jsonl`，SHA256 `a759ec2d337abde063f861a79b1a625d6b76e541c67b49a19b214c18b613a83c`。
说明：`rag/answer/p2_evalset_construction.md`；审计：`rag/answer/p2_evalset_audit.json`；冻结：`rag/answer/p2_freeze.md`。
复跑：`~/search3_venv/bin/python -B rag/answer/p2_build_evalset.py`
当前 `rag/current`：`sha256sum -c SHA256SUMS` 7/7 OK。
状态：已确认并冻结；I0–I3 已完成。后续以 `交接_I阶段_入口.md` 与 `i_stage_summary.md` 为准。

