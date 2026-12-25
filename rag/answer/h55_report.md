# H55：`/search` 回传 `semantics`

- 结论：通过；`handle_search` payload 仅追加 `'semantics': semantics`，检索、排序、系数、prompt/judge、索引均未改。
- OR 实测：`我的课表哪里查` → HTTP 200、`semantics="OR"`、10 条、`took_ms=92.283`；页面首行 class `or-note`，文案“全词未命中，当前按部分词匹配展示，结果可能较宽泛。”。
- AND 实测：`中国人民大学` → HTTP 200、`semantics="AND"`、10 条、`took_ms=408.489`；无 `or-note`。
- 回归：dev doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；时间专项 `10/10`（与 H50/H51 同序）；F0 `4/4`；demo `8/8`、状态差异 `0`、8766 `degraded/model_unavailable`。
- 哈希：server 双份 `2bd06cdac13be03906b8b3ef0092303c5c9f13b621a66c3e277d987cbaff8097`；index 双份 `1faf72a2cdfcbdd81c398073e3e523c0c024f159af165e8724a67f7a4e1aba80`。
- 证据：`rag/answer/h55_or_check.json`、`h55_dev_eval.json`、`h55_time_cases.json`、`h55_f0_check.json`、`h55_demo/`。
- 复跑：`curl -sS --get --data-urlencode 'q=我的课表哪里查' http://127.0.0.1:8765/search`；`cd rag/current && sha256sum -c SHA256SUMS`。
