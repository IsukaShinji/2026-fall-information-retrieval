# C0.5 词法排序 spike 报告

- 评估集：C0b 的 gold 命中 top-50 子集 17/17；池子与 C0b 完全一致（top-50 文档即时切块，同一 chunker；c0_para.sqlite 仅作切块产物校验，不替换检索池）。
- 基线：hit_any 12/17；hit_all 10/17；MRR@5 0.4853；失败 ['dev-004', 'dev-011', 'dev-013', 'dev-014', 'dev-017']
- V1_BM25F：hit_any 12/17；hit_all 10/17；MRR@5 0.4725；Δhit_any +0；失败 ['dev-004', 'dev-011', 'dev-013', 'dev-014', 'dev-017']
- V2_answer_type：hit_any 14/17；hit_all 11/17；MRR@5 0.5147；Δhit_any +2；失败 ['dev-004', 'dev-011', 'dev-013']
- V3_coverage：hit_any 13/17；hit_all 11/17；MRR@5 0.5147；Δhit_any +1；失败 ['dev-004', 'dev-011', 'dev-014', 'dev-017']
- 最佳：V2_answer_type（hit_any 14/17，目标 ≥14/17）
- 类别 Δ（hit_any）：{"报名": {"baseline": 0, "V1_BM25F": 0, "V2_answer_type": 0, "V3_coverage": 0}, "通知": {"baseline": 0, "V1_BM25F": 0, "V2_answer_type": 0, "V3_coverage": 0}, "培养方案": {"baseline": 0, "V1_BM25F": 0, "V2_answer_type": 1, "V3_coverage": 1}, "规章": {"baseline": 0, "V1_BM25F": 0, "V2_answer_type": 1, "V3_coverage": 0}}
- α=0.2 参考（C0 已测）：12/17；C0.5 未重复跑，因 5 条失败均为段内排序。
- 敏感性（仅方向性）：V2 bonus 0.15/0.25/0.35 = 14/17、13/17、13/17；0.25/0.35 的失败 qid 为 ['dev-004', 'dev-011', 'dev-013', 'dev-014']。
- 冻结 scorer（V2）：C0b 基线 BM25（k1=1.2,b=0.3,title×2+heading,doc prior 1.0）+ 0.15×命中 answer-type 数（上限 0.30）；answer-type 以“答案形态”（日期/电话/地址/数字学分/条件格式）判定，不回显问句关键词。
- 剩余失败机制（V2）：dev-004 证据段 gold 内第5段、分数1.6989≥门槛1.3005，被≤2段/文档上限挤出；dev-011 证据段 gold 内第3段、首要点跨块，分数1.7974<门槛1.9460（排序偏低）；dev-013 证据段 gold 内第5段、分数2.0915≥门槛1.8897，被≤2段/文档上限挤出。
- 结论：达到 14/17，冻结 scorer 进 C1。
- 重跑：`cd ~/search3_work/rag/c0_5 && ~/search3_venv/bin/python c0_5_eval.py`