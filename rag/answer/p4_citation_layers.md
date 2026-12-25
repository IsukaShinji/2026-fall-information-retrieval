# P4 引用三层拆分（事后诊断）
结论：事后诊断拆分，不替代主口径 53/80；I0/I1 分版本列示，不合并为“分层提升”。
- 段落精确：I0 answered 49/67、all80 51/80；I1 answered 53/72、all80 53/80。
- 文档级：I0 answered 57/67、all80 61/80；I1 answered 58/72、all80 61/80。
- citation 条数（answered）：I0 {5: 67}；I1 {5: 72}；无 ≠5 条目。
脚注：key_point_any 在 5 段拼接文本上饱和（I0 67/67·80/80、I1 72/72·80/80），无区分度，不作结论指标。
- 邻段归因：8 条 doc-level/para-exact 差额中，p2-001/002/035/036/037 的 gold 段已由 H58 向后邻段扩展并入 `citation.text`（`i0_baseline.json` 的 `adjacent_items` 可见；p2-037 首轮 degraded、复跑 answered）；p2-079 的 gold 在前一段、未扩入；p2-027/028 非相邻。该差额是引用统计口径，不是待改的检索/生成机制。
- 逐条证据保留在 `p4_citation_layers.json`；复跑：`~/search3_venv/bin/python -B rag/answer/p4_citation_layers.py`
