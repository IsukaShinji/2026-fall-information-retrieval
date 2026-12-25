# #1 全卡抽取 → 带引用合成
结论：Pass1 输出格式歧义（n 同时表示事实序号与卡号，指令设计缺陷），机制未获有效检验，不重跑、不合入；answered 26/80，under_refusal 0，degraded 6，support 40/48=0.833333。
- 歧义指纹：n 分布 {1:92,2:73,3:48,4:27,5:19}。
- 1.1 检索恒等：100/100；任何 1 条不一致都会在开跑前停止。
- 1.2 facts：总计 259，空 facts 11/100，分布 {0: 11, 1: 19, 2: 22, 3: 24, 4: 5, 5: 17, 8: 1, 11: 1}，丢弃 0，解析失败 0 条 []。
- 1.3/1.4 状态：{'answered': 26, 'degraded': 6, 'refused_generator_insufficient': 26, 'refused_unsupported_claim': 42}；answered claims 总数 38，平均答案 54.731 字。
- 覆盖 all80：term 21/109=0.1927，judge 21/109=0.1927。
- 覆盖 answered-only：term 21/30=0.7000，judge 21/30=0.7000。
- 超语料：20 条中 answered 0（[]）；degraded 新于 I1：['p2-001', 'p2-020', 'p2-040', 'p2-062', 'p2-072', 'p2-075']。
- 硬门：under=0 True；new degraded≤1 False；support≥0.9805 False；总判 False。
- 可比性：本实验 answered claims 38；I1 p2 存档 claims 143（任务提示的 62 对应阶段一 dev 62–63 claims；p2 实际另列）。short_answer_warning=True。
- 失败原样：p2-001/timeout；p2-020/empty_judge_output；p2-040/timeout；p2-062/timeout；p2-072/timeout；p2-075/timeout；status_breakdown={'answered': 26, 'degraded': 6, 'refused_generator_insufficient': 26, 'refused_unsupported_claim': 42}。
复跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/exp1_full_card_synth.py --resume --workers 4`
