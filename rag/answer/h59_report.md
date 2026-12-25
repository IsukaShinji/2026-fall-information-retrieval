# H59：/search 完全同文去重

- 结论：完全同文去重已生效；H57-03 的 grs/gs 只保留一条，结果仍为 10 条、无 5xx。dev `14/17`、MRR `0.5343`、F0 `4/4` 通过；时间与 demo 的差异均有解释。
- 规则：在全部重排之后、组装输出之前，从 50 条候选按 `simhash` 完全相同且正文 8-gram Jaccard `≥0.95` 判同文；保留先出现的高分行，被删项顺延补足。`0.8–0.95` 的近似项一律保留，同 `sha1` 不作为镜像处理。
- H57-03：去重前 grs/gs 分列第 3、5；去重后只保留 `1b2049bf…`（grs），`d31ff486…`（gs）以 Jaccard `1.0` 移除。50 条候选共删 6 条，输出仍为 10 条。
- 5 条随机抽样：`dev-007/012/017/009/016` 均 HTTP 200、结果 10 条；去重数 `0/2/0/2/0`，同 URL 误删 `0`，同 URL 的不同文档均保留。
- dev 回归：doc17 hit_any `14/17`、hit_all `11/17`、MRR `0.5343`；gate 通过。F0 直连“时间+实体”口径 `4/4`。
- 时间专项：10/10 无错误；与 H58 的 top-5 年份序列同序 `9/10`。case1 的差异来自 `dd8ce907…` 与 `f1b61943…` 的 Jaccard `1.0` 镜像被移除后顺延，时间意图与重排逻辑未改。
- demo：8 条均终态、8766 正常 `degraded/model_unavailable`；与 G2 状态一致 `7/8`，唯一差异仍是 dev-004 由 G2 `refused` 变当前 `answered`（H58 遗留，不是本轮新增）。
- H57-02 记录：研究方向页正文为导航，列表在子页，属语料结构边界，非 chunk 边界。
- 证据：`rag/answer/h59_mirror.json`、`h59_dev.json`、`h59_demo/demo_final.json`；server 双份 `efdfbb58…`，index `1faf72a2…`。
- 复跑：`bash rag/run.sh --port 8765`；`curl 'http://127.0.0.1:8765/search?q=中国人民大学%20校际交换生%20申请%20通知&top=10'`；`~/search3_venv/bin/python -B rag/h7_3/h7_3_dev_eval.py --out rag/answer/h59_dev.json`；`cd rag/current && sha256sum -c SHA256SUMS`。
