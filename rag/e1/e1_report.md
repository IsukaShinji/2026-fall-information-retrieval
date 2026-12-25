# E1.0 + E1a 报告（2026-11-21）

## 结论

- E1.0 通过：`/models` 返回 HTTP 200，可用模型为 `deepseek-flash`、`deepseek-v4-pro`；当前生成模型是 `deepseek-flash`，建议 judge 候选是 `deepseek-v4-pro`。
- `RAG_LLM_JUDGE_MODEL` 仍未设置。`deepseek-v4-pro` 与生成模型同厂商，若采用只能记为 `same_provider`，不能作为跨厂商独立裁判。
- E1a 通过：doc 级 dev 113 / 2025 73 与作业 3 完全一致；段落级 18 条 dev 已按 18 / 17 / 14 三个分母复报。
- E1b 未启动；没有生成本轮答案级支持率、完整度或拒答指标。

## E1.0 模型预检

- 环境变量：`RAG_LLM_API_KEY=set`、`RAG_LLM_BASE_URL=set`、`RAG_LLM_MODEL=set`、`RAG_LLM_JUDGE_MODEL=MISSING`。
- 可用模型：`deepseek-flash`、`deepseek-v4-pro`。
- 当前生成模型：`deepseek-flash`。
- 建议 judge：`deepseek-v4-pro`（推理型优先）；独立性级别只能记为 `same_provider`。
- 结果：`e1_0_models.json`。未打印、未记录 API key 或 Authorization。

## E1a-1 doc 级复报

| 数据集 | nDCG@10 A | nDCG@10 B0 | p | MAP@10 A | MAP@10 B0 | p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dev 113 | 0.177076 | 0.182865 | 0.112289 | 0.118067 | 0.122233 | 0.049895 |
| 2025 73 | 0.288624 | 0.288533 | 0.966403 | 0.249437 | 0.247407 | 0.569643 |

- 脚本原样复跑，bootstrap 10,000；与定稿值在 `1e-6` 内一致，所有检查通过。
- 复跑前后 JSON 的 SHA-256 同为 `5f63d8bada1d75c6f9c6320a4f13d71772176eaeb766119f8093f3702f69b4ac`。

## E1a-2 段落级 18 条 dev

冻结配置：doc top-50 → `para.sqlite` → V2 answer-type 0.15 + cap=2 → top-5。没有重跑或改写索引。

| 分母 | n | hit_any@5 | hit_all@5 | MRR@5 | 要点 Recall@5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 全 18 条 | 18 | 14/18 | 11/18 | 0.4861 | 39/54 = 0.7222 |
| doc 命中 top-50 | 17 | 14/17 | 11/17 | 0.5147 | 39/51 = 0.7647 |
| C1 hit_any 子集 | 14 | 14/14 | 11/14 | 0.6250 | 39/42 = 0.9286 |

- `doc recall@50 = 17/18`；`dev-018` 保留在全 18 分母中，不再被跳过。
- doc 命中 17 条子集与 C1 冻结结果一致：14/17、11/17、MRR 0.5147。
- 未命中 4 条：`dev-004`、`dev-011`、`dev-013`、`dev-018`。
- 已命中但未覆盖全部要点：`dev-007`、`dev-009`、`dev-017` 各缺 1 个要点；合计缺 3/42 个要点。

### 失败分类

| qid | 分类 | 依据 |
| --- | --- | --- |
| `dev-018` | retrieval_miss | gold 文档不在 doc top-50；3 个要点均未进入 top-5 |
| `dev-011` | chunk_boundary | 首要点 `[136,265)` 无法完整落入任一 gold 段落；后 2 个要点在 gold 段落内 |
| `dev-004` | ranking | 3 个要点均可在 gold 段落内定位，但均未进入 top-5 |
| `dev-013` | ranking | 3 个要点均可在 gold 段落内定位，但均未进入 top-5 |
| `extraction_loss` | 0 条 | 18 条中所有要点均能在抽取正文中定位 |

## 守卫与产物

- 只读 `queries_dev.jsonl`；未读取 `queries_test.jsonl`。
- doc 索引 2,001,960,960 B、段落库 8,947,134,464 B，mtime 未变；未改索引、段落库、切块器、scorer 或 prompt。
- 输出未包含 `sk-`、`Bearer`、`Authorization` 或测试集 qid。
- 运行产物：`e1_0_models.json`、`e1a_doc_level.json`、`e1a_para_level.json`。
- 复现：`~/search3_venv/bin/python rag/e1/e1_models_probe.py`（先 source 环境变量）；`~/search3_venv/bin/python rag/e1/e1a_doc_level.py`；`~/search3_venv/bin/python rag/e1/e1a_para18.py`。

## 下一步门

E1b 等 `RAG_LLM_JUDGE_MODEL` 由项目方确定后再跑。E1b 只用 dev：18 answerable + 6 拒答；同时报 answered 子集与全 18 分母，并报引用支持率、词项覆盖、judge 覆盖、误拒率与欠拒率。
