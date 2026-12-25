# P7 配对显著性（纯离线）
结论：over_refusal 13→7 是唯一 p<0.05 项（0.031250），但 7 端点 Bonferroni 阈值为 0.007143，故全部不显著。
| 端点 | I0 | I1 | n10 | n01 | p | Bonf. |
|---|---|---|---|---|---|---|
| R@10 | 72 | 74 | 0 | 2 | 0.500000 | 否 |
| R@50 | 79 | 80 | 0 | 1 | 1.000000 | 否 |
| L2 hit_any | 61 | 63 | 0 | 2 | 0.500000 | 否 |
| answered | 67 | 72 | 1 | 6 | 0.125000 | 否 |
| over_refusal | 13 | 7 | 6 | 0 | 0.031250 | 否 |
| P4 para_exact | 51 | 53 | 1 | 3 | 0.625000 | 否 |
| P4 doc_hit | 61 | 61 | 2 | 2 | 1.000000 | 否 |
Wilson 95%：72/80 [0.814893,0.948452]；53/80 [0.553565,0.756544]；61/80 [0.658592,0.842353]；74/80 [0.845880,0.965175]；20/20 [0.838875,1.000000]；174/175 [0.968347,0.998991]。
support 为 citation 级微平均（174/175），存在同题聚类，不是独立 query 样本；不能把区间当作独立样本置信区间。
敏感性备注：answered 唯一丢失项为 p2-037（I0 answered；I1 首轮 degraded/parse_error，复跑 answered 且 retry_recovered=true）；主口径仍按首轮，不覆盖。
复跑：~/search3_venv/bin/python -B rag/answer/p7_significance.py --out rag/answer/p7_significance.json --report rag/answer/p7_significance.md
