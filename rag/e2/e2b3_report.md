# E2b-3 κ 收口与人工核验（2026-11-21）

## 结论
- B κ=0.6342、C κ=0.6418，均为中等一致；B 偏严，C 偏欠拒。
- D κ=0.5169，未过 0.60，不能作为引用支持主结论；A 无方差，κ 无定义。
- 总分歧 38 条：B=19、C=9、D=10。`e2b3_disagreements_bd_29.csv` 为 B+D 29 条，C 的 9 条单列在 `e2b3_disagreements_c_9.csv`。
- 人工口径：B 要点覆盖 54/102（52.94%）；C 应拒 30/48（62.5%）。
- 引用支持只分栏报：A 100/100，D 1/50；不合并成单一支持率。

## κ
| 任务 | n | 一致率 | κ | 可用性 |
|---|---:|---:|---:|---|
| A 自然引用 | 100 | 100.0% | 无定义 | 不可用（全 support、无方差） |
| B 要点覆盖 | 102 | 81.4% | 0.6342 | 可用但偏严 |
| C 三态判定 | 48 | 81.3% | 0.6418 | 可用但偏欠拒 |
| D 错配引用 | 50 | 80.0% | 0.5169 | 不可作引用支持主结论 |

A+D 合并 κ=0.953808 已撤回：A 全为正例，合并值无解释力。

## D 混淆矩阵
| 人工 \ 机器 | support | partial | contradict | unrelated |
|---|---:|---:|---:|---:|
| support | 1 | 0 | 0 | 0 |
| partial | 0 | 2 | 0 | 0 |
| contradict | 0 | 0 | 4 | 0 |
| unrelated | 3 | 3 | 4 | 33 |

D 的主要错误是把 10 条错配样本中的 3 条判为 support、3 条判为 partial、4 条判为 contradict；judge 比人工更宽。

## 时效欠拒 8 条
- 2 条真缺陷（test-007、test-008）；2 条标注口径冲突（test-010、test-012）；4 条待核（dev-015、dev-017、dev-018、test-003）。
| qid | item_id | 定性 | 说明 |
|---|---|---|---|
| test-007 | C-0031 | true_time_sensitivity | 答案给 2021-09-30，问句未写年份；旧通知被直接当作当前答案。 |
| test-008 | C-0032 | true_time_sensitivity | 答案给 11 月 16 日，未说明年份或适用学期。 |
| test-010 | C-0034 | annotation_conflict | 问句明确写 2013-2014 学年，答案同年份；人工拒答与 gold answerable=True 冲突。 |
| test-012 | C-0036 | annotation_conflict | 问句明确写 2023-2024 学年，答案同年份；人工拒答与 gold answerable=True 冲突。 |
| dev-015 | C-0015 | pending_review | 问 2025 推免方式，top 证据标题为 2015/2021；是否缺少当年文件待核。 |
| dev-017 | C-0017 | pending_review | 流程类问题无年份；人工拒答理由未在样本记录中说明。 |
| dev-018 | C-0018 | pending_review | 政策要求类问题无年份；证据无明显失效标记，需核对拒答口径。 |
| test-003 | C-0027 | pending_review | 问 2026 电话，top 证据含 2026 复试方案；人工拒答与 gold 冲突待核。 |

## judge 可用性
- B：可用，但 judge 倾向判 not_covered；19 处均为人判 covered、机器判 not_covered。
- C：可用，但存在欠拒；8 处人判 should_refuse、机器判 should_answer，另有 test-011 人判 should_refuse、机器判 should_degrade。
- D：不可用于引用支持主结论；错配样本上机器明显偏宽。
- A：不适用；全为正例且无方差。

## 已知缺陷与最小修复
- 时效性欠拒是真实缺陷：问题无年份时，旧通知可被当作当前事实。最小且不污染已验证指标的修复是 F 前端增加“来源年份”标签，只读 URL/标题；检索期时间过滤另立机制。
- B-0044 的章节标题、B-0055 的操作提示是噪音 gold 要点；后续清洗 gold，不改本轮结果。
- test-010/test-012 是人工口径与 gold 冲突，不计为系统欠拒。
- 本轮不实现时间过滤、不改 prompt/scorer/judge/索引，不重跑 test。

## 归档
- `kappa_labels.json` 已移入 `rag/e2/`；完整分歧为 `kappa_disagreements.csv`，κ 原始输出为 `kappa_results.json`。
- 本轮仅做归档与报告，未调用模型、未重跑 test、未改检索或生成配置。
