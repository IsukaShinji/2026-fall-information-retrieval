# #2 拒答二次机会（窄扩池 6–10）
结论：实验内硬门通过，但净增 +2 < 预登记 ≥3 准入门，不合入；首轮 answered 73/100，二轮挽回 2，最终 under_refusal 0，final support 196/197=0.994924。
- 2.3 偏移 0 恒等：100/100；不成立即停，未启用方案 B。
- 2.1 首轮：{'answered': 73, 'degraded:verification_unavailable': 1, 'refused:generator_insufficient': 26}；claims 154；support 193/194=0.994845；judge ms {'n': 100, 'mean': 3670.647, 'p50': 2911.144, 'p95': 8489.754, 'max': 24227.892}。
- 2.2 触发：26 条；可答 6 ['p2-006', 'p2-008', 'p2-027', 'p2-028', 'p2-048', 'p2-075']；超语料 20 ['p2-081', 'p2-082', 'p2-083', 'p2-084', 'p2-085', 'p2-086', 'p2-087', 'p2-088', 'p2-089', 'p2-090', 'p2-091', 'p2-092', 'p2-093', 'p2-094', 'p2-095', 'p2-096', 'p2-097', 'p2-098', 'p2-099', 'p2-100']。
- 2.3 二轮取段：引用数分布 {5: 26}；与首轮 para_id 重叠分布 {0: 16, 1: 8, 2: 1, 4: 1}；对照 p2-028(1)/p2-048(0)/p2-075(4)，两条挽回来自新证据，非重试效应；二轮 judge ms {'n': 26, 'mean': 159.469, 'p50': 0.0, 'p95': 1968.903, 'max': 2177.291}。
- 2.3 实现边界：offset_select 在 ask_near_duplicate 之前切片，合入需改 exclude_para_ids 后顺延；本轮未改。
- 2.4 挽回：['p2-028', 'p2-048']；final answered 75（净 +2）；最终状态 {'answered': 75, 'degraded:verification_unavailable': 1, 'refused:generator_insufficient': 24}。
- 重点 qid：p2-006 refused/generator_insufficient→refused/generator_insufficient；p2-008 refused/generator_insufficient→refused/generator_insufficient；p2-027 refused/generator_insufficient→refused/generator_insufficient；p2-028 refused/generator_insufficient→answered/-；p2-048 refused/generator_insufficient→answered/-；p2-075 refused/generator_insufficient→refused/generator_insufficient。
- 超语料 under_refusal：0 []；degraded [{'qid': 'p2-060', 'judge_error': 'judge_missing_claim'}]，新于 I1 ['p2-060']。
- 硬门：under=0 True；new degraded≤1 True；support≥0.9805 True；总判 True。
复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/exp2_refusal_retry.py --resume --workers 4`
