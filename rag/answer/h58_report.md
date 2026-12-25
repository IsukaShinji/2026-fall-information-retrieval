# H58：/ask 邻段扩展与镜像诊断

- 结论：邻段扩展已生效，未触发强制回退（support 未降、judge P95 增幅 `1.2275×`）；但本轮验收未全过：H57-02 仍拒答，demo `8/8 状态不变` 实际为 `7/8`。
- 实现：`retrieve_for_ask` 选中段落后，仅当其同 `sha1` 的下一段存在、非空且合并正文 `≤800` 字时并入同一 citation；不新增 citation 名额，仍为 5 条。server 双份 `315f3cd2…`。
- H57-02：`refused / generator_insufficient`，5 citations，`adjacent_expanded=4`；引用含教师招聘、专职研究员、博士后出站对象、教师介绍与魏哲巍，但“教师研究方向介绍”正文仅 `82` 字导航，研究方向列表不完整，判“主题部分覆盖、未 answered”。
- dev-004：基线 `refused/generator_insufficient` → 本轮 `answered`，claims `4`、support `4/4`、term coverage `1/3`、`adjacent=4`；dev-011：`answered`，claims `6`、support `6/6`、term coverage `3/3`、`adjacent=5`。
- dev 24 在线：answered `16`、refused `7`、degraded `1`；support `51/51=1.0`；judge P50 `3945.052 ms`、P95/max `28579.742 ms`，为基线 `23283.669 ms` 的 `1.2275×`（≤1.3，未回退）。
- 回归：dev doc17 hit_any `14/17`、hit_all `11/17`、MRR `0.5343`；时间专项 `/search 10/10`（与 H51 同序；`/ask 9/10`，case3 变化仅来自邻段合并后的 evidence 文本，时间逻辑未改）；F0 `4/4`。
- demo：8 条均终态，8766 为 `degraded/model_unavailable`；严格状态差异 `1`（dev-004 `refused→answered`），`verdict=FAIL`，其余 7 条与基线一致。dev-017 额外 degraded，judge `45414.513 ms`，属 45s 尾部。
- 镜像：H57-03 的 grs/gs 两页段落正文完全相同，simhash 均为 `0xee822acadda845f0`，Hamming `0`、Jaccard `1.0`、文档相似度 `1.0`，命中 `≤10 / ≥0.8` 阈值；`/search` 同时出现是“未走去重”，不是“差异 >0.8”。`/ask` 的镜像去重应只保留其一。
- 边界：邻段扩展增加证据长度；本次 judge P95 增幅可控，但 dev-017 说明 45s 上限尾部仍会偶发 degraded。未改时间 `×0.8/×0.9`、实体/短语系数、current 阈值、prompt/judge prompt、索引。
- 证据：`rag/answer/h58_adjacent.json`、`h58_dev_eval.json`、`h58_time_cases.json`、`h58_f0_check.json`、`h58_demo/demo_final.json`、`h58_mirror.json`。
- 复跑：`bash rag/run.sh --port 8765`；`~/search3_venv/bin/python -B rag/h7_3/h7_3_dev_eval.py --out rag/answer/h58_dev_eval.json`；`~/search3_venv/bin/python -B rag/h13/h13_demo8.py`；`cd rag/current && sha256sum -c SHA256SUMS`。
