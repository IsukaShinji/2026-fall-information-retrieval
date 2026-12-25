# H51：短语/实体互斥与 judge 45s

- 结论：通过。实体冲突文档的标题短语因子封顶 `1.0`，离线 h7_3 链路已与 `/search` 对齐；judge 独立超时 `45s`、`retries=0`，生成仍保留 `1` 次重试。
- 代码：`phrase_doc_info` 接收冲突 sha1 集合，冲突文档不再获得 `1.6/1.1` 短语增益；无冲突文档系数不变。`rerank_paragraphs_phrase` 与 `rerank_search_docs_phrase` 均传入 `entity_doc_info` 的冲突集合。
- judge：`LLM_JUDGE_TIMEOUT` 默认 `45`，非法值回退 `45`；`verify_answer` 以该超时调用且不重试；生成路径仍为 `LLM_TIMEOUT=30`、`retries=1`。
- 离线对齐：`rag/h7_3/h7_3_cases.py` 的 `search_case` 补跑 phrase 与 entity-tree 重排，记录 `phrase_changed/phrase_capped/tree_changed`。
- 实体用例：`6/6` 通过；`最新英语口译培养方案` 的 `/ask` top-1 非笔译方案且 `conflict=false`，第 5 条笔译方案居末；`/search` 短语封顶 `4` 篇。
- dev 检索：doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；时间专项 `10/10`（与 H47-B/H34 同序；`h11_2` 内置 H5E 旧基线比较仍为 `false`，属既有差异）；F0 `4/4`。
- dev 在线：answered `16/18`、拒答 `6/6`、degraded `0`；support `57/57=1.0`；claims `53`、P95 `9`；judge P50 `2994.82 ms`、P95/max `23283.669 ms`。
- H50 复核：H50 的 `15/18` 是 judge `30s` 尾部随机命中（dev-001 judge `30158.938 ms`）；H51 用 `45s` 上限复跑恢复 `16/18`。
- 版本：VERSION `h51-20261128`；server 双份 `bf2bc36bdebf934569f5a3055ef3dab5590361485c393098b14ef18f3cb5a1b6`；index 双份 `1faf72a2cdfcbdd81c398073e3e523c0c024f159af165e8724a67f7a4e1aba80`；`/ask` 前端超时 `115s`。
- demo：`8/8`、状态差异 `0`、test-007 首条 `2021-09-06`、8766 `degraded/model_unavailable`；证据 `rag/answer/h51_demo/`。
- 证据：`rag/answer/h51_entity6.json`、`h51_dev18.json`、`h51_dev_eval.json`、`h51_time_cases.json`、`h51_f0_check.json`。
- 复跑：`~/search3_venv/bin/python -B rag/h7_3/h7_3_cases.py`；`~/search3_venv/bin/python -B rag/h7_3/h7_3_dev_eval.py --out rag/answer/h51_dev_eval.json`；`cd rag/current && sha256sum -c SHA256SUMS`。
