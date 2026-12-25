> **封板对齐说明（2026-12-14）**：本文件为首轮脚本因 `p2-037` `parse_error` 触发自动回退的中间态记录；首轮 degraded 仍如实计入主表。经预置复跑规则 3/3 复跑核实（3/3 answered），最终裁决保留 S1（Q=`850f5b4e…`），详见 `rag/answer/i1_merge_report.md`。不得据本文件回退记录否定最终裁决。

结论：S1 未过 L3 硬门（首轮 degraded=1，p2-037 parse_error；retry_recovered=1 不覆盖首轮），已回退 Q 文件，S1 不保留。
dev：14/17、11/17、MRR 0.544118（门 14/11/≥0.5343）；时间 10/10、F0 4/4、demo 8/8 差异 0、实体 6/6。
50 抽样：非超语料异常 2/3（H32-008、H32-048），总异常 7/8，OOC 拒答 10/10。
鲁棒：200=30/30、400=10/10、5xx=0；采集器初版把 10 条预期 400 误记 crashed，按原始 rows 复核 crashed=0（未重跑，不改 L3 结论）。
/search bench：n=600，p95 255.75 ms、max 301.86 ms（≤345）。
L3 对比：answered 67→72、over 13→7、degraded 0→1、citation 51→53/80、support micro 0.980519→0.994286、judge p95 9387.446→10550.075 ms。
L3 覆盖：term 64/109（all80）/ 64/97（answered）；judge 70/109 / 70/97；support macro answered 0.99537。
超语料：拒答 20/20、under 0、degraded 0；/search 200=20/20。
p2 动态（doc80）：R@10 74、R@50 80、doc MRR 0.645551；any/all 63/60、L2 MRR 0.540625、points 87/109。
p2 固定（doc79）：R@10 74、R@50 79、doc MRR 0.653722；any/all 63/60、L2 MRR 0.547468、points 85/107。
回退：Q 已恢复 fd9e535f…（与 .bak_i1 逐位一致）；8765/8766 已停；未调阈值、未改词表补测。
机制：Q 改前 fd9e535f… → 改后 850f5b4e…；DOMAIN_STOP=122、S1 sha 2a420e9b…；wordlist b16686d0…；diff 仅常量行。
基线：server 3d4a4461…、index 1faf72a2…、evalset a759ec2d…；VERSION h51-20261128。
复跑：set -a; . ~/.config/rag_llm.env; set +a; bash rag/run.sh --port 8765（另起 8766 坏 base_url）；~/search3_venv/bin/python -B rag/answer/i1_phaseb.py --base http://127.0.0.1:8765
