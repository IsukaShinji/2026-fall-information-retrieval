# E1b 报告（D1.3，2026-11-21）

## 结论

- dev 24 条全部跑完：18 answerable + 6 拒答；最终 `degraded=0`，首次 degraded 也为 0。
- 18 answerable 中 15 条 answered，`answer_rate=15/18=83.33%`；3 条 over-refusal（`dev-004/011/013`，均为 `generator_insufficient`）。
- 6 条拒答全部 refused：`refusal_accuracy=6/6=100%`；`under_refusal=0/6`，未出现 out-of-corpus 被硬答。
- 引用支持率：51 个 citation pair 全部 support，micro = macro = `1.0`。judge 是 `deepseek-v4-pro`，与生成模型 `deepseek-flash` 同厂商，`judge_independence=same_provider`；该数字只可降权报告，主结论留给 E2 人工 κ 或跨厂商复核。

## 完整度

| 口径 | 全 18 分母 | answered 子集 |
| --- | ---: | ---: |
| 词项覆盖（确定性） | 26/54 = 48.15% | 26/45 = 57.78% |
| judge 覆盖（语义） | 25/54 = 46.30% | 25/45 = 55.56% |

- 两套口径 `coverage_unavailable=0`；15/15 answered 的要点 judge 调用成功。
- E1a 段落层覆盖上限为 `39/54=72.22%`。E1b 两套覆盖均低于上限，`external_knowledge` 未触发；不能把 dev-018 在 gold top-5 之外的点自动判为模型使用了外部知识。
- 词项口径下 14/18 条至少覆盖一个要点、3/18 条覆盖全部要点；judge 口径下 15/18 条至少覆盖一个、2/18 条覆盖全部。

## 答案形态与耗时

- `claim_density=2.867` claim/answer；`2.351` claim/100 字符；answer 长度 mean/p50/max = `121.933 / 81 / 444` 字符。
- 全 24 条 generation mean/p50/max = `2105.338 / 1818.856 / 5936.226 ms`；citation judge = `3610.535 / 2276.142 / 21778.880 ms`；total = `6924.008 / 5908.132 / 24875.296 ms`。
- answered 15 条 generation = `2513.833 / 2020.863 / 5936.226 ms`；judge = `5776.857 / 3671.734 / 21778.880 ms`；total = `9531.903 / 6871.765 / 24875.296 ms`。

## 失败与诊断

- `over_refusal=3`：`dev-004/011/013` 均由生成器返回 insufficient，答案未产出；这是首段排序/覆盖不足向下游传导，不是检索成功后的拒答。
- `generation_insufficient=1`：`dev-005` 的 E1a 证据层命中，但答案只给出报到时间；词项 0/3、judge 1/3，属于“答了但不完整”。
- `degraded=0`、`under_refusal=0`、`no_citation=0`、`invalid_citation=0`、`unsupported_claim=0`。
- `dev-018` 在 E1a 为 gold doc top-50 miss，但 `/ask` 从其他检索到的页面作答，10/10 引用对 support、judge 覆盖 2/3；按本轮“非 answered 或零覆盖才归类”的规则不记失败，单独列入 `gold_doc_miss_answered` 诊断。

## D1.3 与产物

- D1.3 只改 server 的 `judge_independence`：同模型 `self_judge`、同 base URL `same_provider`、否则 `cross_provider`；冒烟确认 `judge_model=deepseek-v4-pro`、`self_judge=false`、`judge_independence=same_provider`。检索、评分、prompt、判定规则未改。
- 产物：`e1b_answers.jsonl`（24 行完整响应）、`e1b_metrics.json`、`e1b_run.py`；服务副本 `rag/d1/server.py`，旧版保留为 `server_d1_2b.py`。
- doc 级复报日志：`eval_map_v3_rerun.stdout` 与 `eval_map_v3_rerun.stderr`（stderr 为空），随本报告归档；对应 E1a-1 的 113/73 复跑。
- 未读 `queries_test.jsonl`；doc/para 索引 mtime 与大小未变；日志和结果无 API key、`Authorization` 或 `Bearer`。
- 重跑：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python rag/e1/e1b_run.py`；只重算分类/metrics：加 `--recompute-from-jsonl`。
