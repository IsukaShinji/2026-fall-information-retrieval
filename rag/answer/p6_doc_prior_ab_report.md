# P6 DOC_W 结构诊断 + A/B 回放
结论：B0 引用恒等 100/100；18 条失败中 DOC_W=0 使 gold 段前移 7、不变 4、后退 7。
- P6.1：dn 极差 1.000000、σ 0.272253；sp 极差 1.000000、σ 0.197266；dn/sp 中位 0.939183、p95 7.818214。
- 分值量级：A2a/A2b/A1p/A1q finish_max = 1.2/1.1/1.0001/1.0001；无 0–50 桶化，A1 为 0–1 量级。
- B0：dev 14/17·11/17·0.544118；p2 63/80·60/80·0.540625·87/109；citation 53/80；五类Δ +0/+0/+0/+0/+0；gate=False。
- A2a：dev 13/17·11/17·0.519608；p2 63/80·59/80·0.530625·86/109；citation 52/80；五类Δ -1/+0/+0/+1/+0；gate=False。
- A2b：dev 13/17·11/17·0.509804；p2 64/80·60/80·0.513125·87/109；citation 53/80；五类Δ +0/+0/+0/+1/+0；gate=False。
- A1p：dev 13/17·11/17·0.504902；p2 61/80·56/80·0.501875·83/109；citation 50/80；五类Δ -2/-1/+0/+1/+0；gate=False。
- A1q：dev 13/17·11/17·0.475490；p2 63/80·58/80·0.522083·85/109；citation 54/80；五类Δ -1/+0/+0/+1/+0；gate=False。
- 门：dev any≥14、all≥11、MRR≥0.544118；p2 any≥63；citation≥56；五类任一类不得 −2。
决定：未过门 → 永久关闭 DOC_W 假设，不再开同类实验；不合并、不进在线复测。
D1：i1_stopwords.json 顶层 pending 已改为 adjudication_resolved；sha256 cf9875f8… → 7f5938c5…。
D2：i1_merge_report.md 第 6 行、交接_I阶段_入口.md 第 47 行已补“首轮 degraded 1（p2-037 生成 parse_error，连跑 3/3 answered，按附解释通过）”。
复跑：`~/search3_venv/bin/python -B rag/answer/p6_doc_prior_ab.py --all`
