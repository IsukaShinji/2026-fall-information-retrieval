I1 结论：无变体可自行过门；S2/S3 仅因分层 -1 待裁决。
S0｜词表 2｜dev doc17 any/all/MRR 14/11/0.5343（18: 14/11/0.5046）｜p2 L0 R@10/R@50/MRR 72/79/0.640744｜PASS
S0｜L2 all any/all/MRR/pt 61/58/0.538125/83/109｜doc_hit 61/58/0.544937/83/107｜五类 any 17/16/14/14/0（Δ0+0+0+0）
S0｜sem AND/OR/EMPTY 0/80/0｜used μ 12.45｜OR→AND 0｜降Top3 none｜H8 ref51=51,baseline_act=None
S1｜词表 122｜dev doc17 any/all/MRR 14/11/0.5441（18: 14/11/0.5139）｜p2 L0 R@10/R@50/MRR 74/80/0.645551｜FAIL(doc_hit_mrr_ge_0.544937)
S1｜L2 all any/all/MRR/pt 63/60/0.540625/87/109｜doc_hit 63/60/0.540625/87/109｜五类 any 17/16/14/16/0（Δ0+0+0+2）
S1｜sem AND/OR/EMPTY 0/80/0｜used μ 12.14｜OR→AND 0｜降Top3 p2-017:doc1→2,l2:1→3, p2-015:doc1→1,l2:1→2, p2-043:doc16→19,l2:None→None｜H8 ref51=51,act=51,match=True
S2｜词表 160｜dev doc17 any/all/MRR 14/11/0.5441（18: 14/11/0.5139）｜p2 L0 R@10/R@50/MRR 73/80/0.676473｜PENDING(招生报名-1,课程培养-1)
S2｜L2 all any/all/MRR/pt 61/58/0.550208/87/109｜doc_hit 61/58/0.550208/87/109｜五类 any 16/15/14/16/0（Δ-1+-1+0+2）
S2｜sem AND/OR/EMPTY 2/78/0｜used μ 11.38｜OR→AND 2｜降Top3 p2-015:doc1→1,l2:1→None, p2-049:doc1→1,l2:1→None, p2-035:doc2→2,l2:5→None｜H8 ref51=51,act=51,match=True
S3｜词表 171｜dev doc17 any/all/MRR 14/11/0.5441（18: 14/11/0.5139）｜p2 L0 R@10/R@50/MRR 73/80/0.676473｜PENDING(招生报名-1,课程培养-1)
S3｜L2 all any/all/MRR/pt 61/58/0.550208/87/109｜doc_hit 61/58/0.550208/87/109｜五类 any 16/15/14/16/0（Δ-1+-1+0+2）
S3｜sem AND/OR/EMPTY 2/78/0｜used μ 11.28｜OR→AND 2｜降Top3 p2-015:doc1→1,l2:1→None, p2-049:doc1→1,l2:1→None, p2-035:doc2→2,l2:5→None｜H8 ref51=51,act=51,match=True
决策：提交用户裁决分层下降；不进入 Phase B、不改运行副本、不调阈值补偿。
复跑：~/search3_venv/bin/python -B rag/answer/i1_stopwords.py --evalset rag/answer/p2_evalset.jsonl --variants s0,s1,s2,s3 --out rag/answer/i1_stopwords.json --report rag/answer/i1_stopwords_report.md
2026-11-30 裁决：S2/S3 否决，停用词表止于 S1（122 词）；本文数值保持原样。
