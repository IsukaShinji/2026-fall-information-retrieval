# H38-B 报告：prompt v1/v3 离线 A/B
结论：未通过；同 query、同 citations，仅替换生成 system prompt；不上在线 A/B。
answered：原始 answered 子集 15/15（全 18 为 15/18），v1 重放 14/15，v3 15/15。
覆盖：term 26/45→28/45；judge 25/45→23/45；6 个真实缺口点改善 0/6。
claims：原始 43→v3 49（×1.1395；v1 重放 34→v3 ×1.4412）。
支持率：1.0000→1.0000；答案长度均值 121.933→132.267。
judge P95：21778.88→8766.133 ms（×0.4025；v1 重放 17930.793 ms）。
硬门槛：answered_not_dropped=PASS；claims_within_1_5x=PASS；judge_p95_within_1_3x=PASS；judge_coverage_up_3=FAIL；support_rate_not_down=PASS；all_pass=FAIL
dev-009 p2：judge False→False；term True→True。
dev-002 p3：judge False→False；term False→False。
dev-005 p2：judge False→False；term True→True。
dev-005 p3：judge False→False；term False→False。
dev-010 p3：judge False→False；term False→False。
dev-016 p3：judge False→False；term False→False。
复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/h38b_ab.py`；H38-C1 后续见 `h38c_report.md`（split_claims 分号误杀修复）。
