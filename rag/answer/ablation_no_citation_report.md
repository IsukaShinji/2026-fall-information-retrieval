# 无引用约束自由生成对照（p2 100 条）
结论：去掉引用编号与强制拒答后，answered 72→76、over_refusal 7→4、degraded 1→0；覆盖率上升但忠实度与超语料拒答需同时看。
- A（I1 有引用约束）：term all80 64/109=0.5872；judge all80 70/109=0.6422；citation support 174/175=0.994286；平均答案 81.583 字。
- B（无引用约束）：term all80 72/109=0.6606；judge all80 82/109=0.7523；平均答案 97.671 字。
- B claim 级支持：107/107=1.0（support+partial 1.0；contradict 0；judge 失败 2 条：p2-054,p2-064，error=timeout）。
- B answered-only：term 72/104=0.6923；judge 82/104=0.7885。
- 超语料 B：拒答 19/20=0.9500；under_refusal 1；degraded 0。
- 引用 ID 复核对齐：100/100；不一致 []。
- B 耗时：generation p50/p95 1100.858/3244.215 ms；claim judge p50/p95 6393.826/18922.727 ms。
- 口径：A 的 support 是 I1 原 citation 级微平均；B 无引用，故按 claim 对 5 条证据合并判定，二者分母不同，不直接相减。
复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/ablation_no_citation.py --resume`
