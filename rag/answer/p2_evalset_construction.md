# 第二阶段评测集构造说明（p2-20261129）

## 结论

`rag/answer/p2_evalset.jsonl` 共 100 条：80 条可答 + 20 条应拒答；五类各 20 条。未覆盖 `queries_dev.jsonl`，未读取 `queries_test.jsonl`，未改 `rag/current/`、检索、排序、切块或 prompt。

## 构造口径

- 可答项来源：`~/search3_work/rag/eval/candidates_20261120.csv` 的 B1 候选池（71 可答 / 12 拒答）与 `~/search3_work/para_index_v1/para.sqlite`。每条题面重新表述，只问已核验段落中的事实。
- 超语料项：人工新写 20 条，覆盖未来信息、个人信息、实时状态和校外范围；均显式 `should_refuse=true`。
- gold 口径：可答项均带 `gold_para_ids` 与 `gold_spans`；80 条共 86 个去重 gold 段落。引文逐条在对应段落原文中定位成功。
- 字段：沿用 dev 的 `qid/query/category/answerable/gold_urls/key_points/evidence_snippets/char_spans/should_refuse/refusal_label/refusal_reason/split/source_candidate_id/notes`，另加 `gold_sha1/gold_para_ids/gold_spans`。
- 分层：招生报名 20、课程培养 20、时间通知 20、超语料 20、复合长句 20。

## 查重与校验

- 与 dev：题面 exact 0/100；4-gram Jaccard ≥0.50 为 0 条。
- 与 `h62_sample50.json` 50 条：题面 exact 0/100；4-gram Jaccard ≥0.50 为 0 条。
- 新集内部：4-gram Jaccard ≥0.60 为 0 对。
- 与 dev 的 gold 文档重叠：24/80 条，涉及 18 个 URL；均为同页不同事实，非题面重复。此口径在 `p2_evalset_audit.json` 明示。
- 结构校验：100 个唯一 qid；80 条可答均有 gold 段落；20 条拒答 gold 全空；86 个 `para_id` 全部存在，引文全部包含于对应段落。

## 复跑

```bash
~/search3_venv/bin/python -B rag/answer/p2_build_evalset.py
wc -l rag/answer/p2_evalset.jsonl
sha256sum rag/answer/p2_evalset.jsonl
```

## 边界

- 未读 test；未重跑检索或 LLM；本步只造尺子，不产生系统分数。
- B1 候选池与 dev 有同页重叠，故本集适合作为“更大评测集”的首版，但不能宣称 gold 文档完全独立于 dev。若后续要求 pure-unseen 文档集，应另建 `p2_evalset_v2`，不得回改本集。

