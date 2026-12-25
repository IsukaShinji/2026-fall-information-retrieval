# H9 报告（2026-11-25）

**结论**：B 档（top_k=100）未通过收益门，回退并保留默认 `RAG_DOC_TOP_K=50`；扩池无收益。
- 配置：`/ask` 文档召回与 `/search` 时间/实体重排池读取 `RAG_DOC_TOP_K`；默认 50，显式设 100 才走扩池。
- dev A：all18 `hit_any=14`、`hit_all=11`、`MRR=0.5046`；doc17 `14/11/0.5343`。
- dev B：all18 `13/10/0.4768`；doc17 `13/10/0.5049`；Δhit_any `-1`、ΔMRR `-0.0278`。
- doc recall：A/B 的 `@50` 与 `@100` 均为 `17/18`；dev-018 两档均未进池（AND 仅 21 篇，pool 378 段，gold top-5 无排名）。
- 时间专项：A `10/10`；B 仅 `3/10` 保持 H5j，7 条 ask 年份序列发生回归；实体用例 A/B 均 `6/6`。
- retrieval：A `P50=234.791ms / P95=315.281ms`；B `264.933 / 358.869ms`；P95 增幅 `+43.588ms`（<300ms）。
- 判定门 `hit_any_delta>=1 & MRR_delta>=0 & P95_delta<300ms` 未过：hit_any 与 MRR 均下降，故 `recommended_top_k=50`。
- F0：默认 50 下 `dev-001/006/008/024` 的 rank/sha1/score `4/4` 一致。
- 哈希：`rag/h8/SHA256SUMS` 已补 3 项；全仓目标 `388/388`。
- 复跑：`~/search3_venv/bin/python rag/h9/h9_ab.py`；`.../h9_bench.py`；`.../h7_3_f0_check.py`；各目录 `sha256sum -c SHA256SUMS`。
