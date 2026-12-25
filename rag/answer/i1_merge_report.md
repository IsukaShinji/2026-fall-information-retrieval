结论：S1 已合入并收口，Q=850f5b4e；p2-037 连跑 3/3 answered，按“附解释通过”保留，未回退。
归档：复制时与运行副本同为 fd9e535f（逐位一致）；首行加只读注释后归档 sha 3d50c25b；路径 rag/answer/i1_q_baseline_fd9e535f.py。
合入：diff 仅 DOMAIN_STOP 常量行；122 词，Q 改后 850f5b4e；VERSION h51-20261128 未动。
轻检：dev 14/17、11/17、MRR 0.544118；时间 10/10；F0 4/4；demo 8/8；实体 6/6。
p2-037：3/3 answered；引用第4/5位=3452621/1439288；I0=3452622/878839，差异如实记，不写“完全一致”。
I1 成绩：L3 answered 72/80、over 7、首轮 degraded 1（p2-037 生成 parse_error，连跑 3/3 answered，按附解释通过）、support 0.994286、citation 53/80、judge p95 10550。
50 抽样：总异常 7（非超语料 2）；/search p95 255.75 ms（n=600）。
degraded 口径：首轮一律如实计；reason∈{parse_error,尾部超时}、retry_recovered=true 且同 qid 复跑 answered → 附解释通过；同 qid 同哈希连续 2 次 degraded → 系统性失败。
结论行：停用词表到此为止，不再调词表/阈值。
重要：该 Q 被 rag/current/server.py import；合入后 rag/current 7/7 不再代表阶段一查询行为。
复验：rag/current SHA256SUMS 7/7；8765/8766 已停；未读 queries_test.jsonl。
复跑：set -a; . ~/.config/rag_llm.env; set +a; bash rag/run.sh --port 8765；另起 8766 坏 base_url；python -B rag/answer/i1_phaseb.py --base http://127.0.0.1:8765。
