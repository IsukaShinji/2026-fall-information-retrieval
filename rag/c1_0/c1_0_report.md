# C1.0 cap × scorer 六格消融

- 口径：C0b 的 gold 命中 top-50 子集 17/17；400 页试点、同一 chunker、不读 test；17 条只作方向判断。

| cap | scorer | hit_any@5 | hit_all@5 | MRR@5 | 失败 qid |
| --- | --- | --- | --- | --- | --- |
| 2 | baseline | 12/17 | 10/17 | 0.4853 | dev-004,dev-011,dev-013,dev-014,dev-017 |
| 3 | baseline | 12/17 | 10/17 | 0.4853 | dev-004,dev-011,dev-013,dev-014,dev-017 |
| 4 | baseline | 13/17 | 10/17 | 0.4971 | dev-004,dev-011,dev-013,dev-014 |
| 2 | V2_0.15 | 14/17 | 11/17 | 0.5147 | dev-004,dev-011,dev-013 |
| 3 | V2_0.15 | 14/17 | 11/17 | 0.5147 | dev-004,dev-011,dev-013 |
| 4 | V2_0.15 | 14/17 | 11/17 | 0.5147 | dev-004,dev-011,dev-013 |

- 选择规则：hit_any≥14 中 baseline 优先、cap 小优先、再比 hit_all/MRR；选中 **V2_0.15 + cap=2**（hit_any 14/17，hit_all 11/17，MRR 0.5147）。
- 结论：cap 2/3/4 下 V2 完全相同，cap 不解释增益；baseline 最高 13/17，故仍需 V2。C1 冻结 scorer=V2_0.15、cap=2；未调 bonus、未引入新依赖、未建 C1。
- 重跑：`cd ~/search3_work/rag/c1_0 && ~/search3_venv/bin/python c1_0_eval.py`