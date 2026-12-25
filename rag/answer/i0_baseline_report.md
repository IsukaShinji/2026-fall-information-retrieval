# I0 只读基线（三层拆分测量 · 2026-11-29）
结论：可答 80 条；/search R@10 72、R@50 79、MRR@10 0.6407；离线段落 any/all 61/58、MRR 0.5381；/ask answered 67、over-refusal 13、degraded 0；超语料 /search 200 20/20、拒答 20/20、under-refusal 0。
口径纠偏：阶段一 doc17 14/17、hit_all 11/17、MRR 0.5343 与 c1_hit14 11/14、0.6488 来自离线段落重排 top-5（cap=2），不是 /search 文档级，也不是 /ask citation；/search 与 /ask 检索管线分叉，本报告三层分开，不与 14/17 混比。
冻结：server `3d4a4461…`、index `1faf72a2…`、evalset `a759ec2d…`；100=80 可答 + 20 超语料，五类各 20。
## 五类分层
| 分层 | 可答 | doc R@10/MRR/R@50 | para any/all/MRR/pt (all80) | doc_hit any/all/MRR/pt | ans/ref/deg | cite | support µ/χ | term/judge all80 | 失败计数 |
|---|---:|---|---|---|---:|---|---|---|
| 招生报名 | 20 | 18/0.646/20 | 17/17/0.578/20/24 | 17/17/0.578/20/24 | 18/2/0 | 14/20 | 1.0000/1.0000 | 0.4583/0.3750 | doc=0,para=3,chunk=3,over=2,gen=9,judge=0,under=0 |
| 课程培养 | 20 | 19/0.740/20 | 16/15/0.562/17/24 | 16/15/0.562/17/24 | 16/4/0 | 13/20 | 1.0000/1.0000 | 0.5833/0.5417 | doc=0,para=4,chunk=3,over=4,gen=5,judge=0,under=0 |
| 时间通知 | 20 | 19/0.600/20 | 14/13/0.525/20/25 | 14/13/0.525/20/25 | 19/1/0 | 12/20 | 0.9756/0.9825 | 0.4400/0.7200 | doc=0,para=6,chunk=3,over=1,gen=13,judge=0,under=0 |
| 复合长句 | 20 | 16/0.577/19 | 14/13/0.487/26/36 | 14/13/0.513/26/34 | 14/6/0 | 12/20 | 0.9600/0.9762 | 0.5556/0.6667 | doc=1,para=5,chunk=2,over=6,gen=4,judge=0,under=0 |
| 超语料 | 0 | — | — | — | 0/20/0 | — | — | — | under=0,judge=0 |
性能/损耗：support µ 0.9805、χ 0.9900；term/Judge all80 0.5138/0.5872；dedupe 77、adjacent 280；took p95 13719.842 ms、judge p95 9387.446 ms；retry 0→0。
交接：唯一入口 `交接_I阶段_入口.md`；I0 只读基线先于归因/补料/停用词。复跑：`set -a; . ~/.config/rag_llm.env; set +a; bash rag/run.sh --port 8765` 后运行 `~/search3_venv/bin/python -B rag/answer/i0_baseline.py`
