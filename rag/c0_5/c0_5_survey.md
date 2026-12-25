# C0.5 开源调研（≤1 页）

核验时间：2026-11-20；方法：GitHub API + PyPI JSON + LICENSE 原文；未安装任何依赖。

| 项目 | 看什么 | 可复用点 | 是否采用 | 许可证 / 维护 |
| --- | --- | --- | --- | --- |
| LangChain | RecursiveCharacterTextSplitter 等切块器 | 句子/段落边界优先、chunk overlap、metadata 随块 | 不采用。C0a 切块已过 20/20 且需精确 char offset、表格整行；换切块器会破坏 `para.text == doc_text[start:end]` 契约并引入重依赖。只借“边界优先”思想 | MIT；2026-11-20 仍活跃（149,963 stars） |
| LlamaIndex | SentenceSplitter / 节点 metadata | heading_path 作为块级上下文 | 不采用。理由同上；C0a 已实现 heading_path | MIT；2026-11-20 活跃（52,967 stars） |
| SQLite FTS5 `bm25()` | 字段权重、列级 bm25 | 用 `bm25(fts, w1, w2, ...)` 做列权重 | 部分采用。现有 `para_fts` 是 contentless 单列 jieba 预分词，无法表达分字段长度归一化；C0.5 在 Python 内实现 BM25F，候选检索仍用 FTS5 | SQLite 公共领域；FTS5 随 SQLite 维护 |
| bm25s | 稀疏 BM25 索引与打分 | 预分词后稀疏打分、长度归一化 | 不采用。需要自建索引，17 条 dev 的 spike 不值得替换现有 FTS5；只参考打分公式 | MIT；0.3.16（2026-10-28） |
| rank_bm25 | 纯 Python BM25 参考实现 | Okapi BM25 的 k1/b 与 idf 口径 | 不采用为依赖。实现仅 20 行，直接内联更可控 | Apache-2.0；最后发布 2022-02-16（维护停滞） |
| ir_measures | `hit@k`、`MRR`、`nDCG` 定义 | 指标口径（命中/首位相关/截断） | 不采用为依赖。17 条查询手写指标即可，避免新增包 | Apache-2.0；0.4.3（2025-11-25） |
| pytrec_eval | TREC 评测口径 | `recip_rank`、`P@k` 的截断定义 | 不采用。C++ 扩展对当前规模过重 | MIT；最后发布 2020-09-07 |
| RAGAS | faithfulness / answer relevance | 引用支持率、忠实度的定义（E 板块用） | C0.5 不采用（无 LLM）。E 板块再评估；只借定义 | Apache-2.0；0.4.4（2026-11-14） |
| DeepEval | LLM 裁判、faithfulness | 裁判 prompt 与一致性检查 | C0.5 不采用。E 板块再评估 | Apache-2.0；4.3.4（2026-11-11） |

结论：C0.5 不引入新依赖，不换框架；只内联 BM25F、answer-type 规则与 query-term coverage 三个机制。
