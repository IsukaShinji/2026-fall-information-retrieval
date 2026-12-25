# H8 报告（2026-11-25）

**结论**：dev-018 的“虚词导致 AND 卡死”成立，但不是唯一门；当前 AND 仅 21 篇且 gold 不在其中，去掉“以/什么”后 gold 仍仅第 51，继续被 top-50 截断。
- ① `什么`：doc 级 df `53,070`，其中 `body_len>=50` 也是 `53,070`。
- ② 线上 tokenize/DOMAIN_STOP：`used=以/同等学力/申请/硕士学位/，/课程/考试/有/什么/要求/？`；逐词 df `221970/54499/51573/14801/0/120068/15071/207354/53070/108771/0`，完整表见 `h8_dev018.json`。
- ③ AND 表达式命中 `21`；limit 9/10 探针均 capped，`21>=10`，因此 `semantics=AND`、未进入 OR 兜底；OR 对照为 `350,342`。
- ④ gold `25b3d48a813df2eeeb57c78e6479e5c3e7833cfb`（body_len `15,659`）不在当前 AND 的 top-1000；AND 实际只返回 `21` 篇。阻塞缺失词为 `以`、`什么`；`，`、`？` df 为 0，不形成额外约束。
- 诊断：去掉`以`、`什么`与标点后 AND 命中 `839`，gold 排第 `51`；去掉全部虚词只解决召回资格，仍差一位进 top-50。
- 已知边界：重排只作用于 `Q.search` 的 top-50，截断后 gold 无法补回；dev-018 当前更早一步被 AND 排除，且修正虚词后仍卡在第 51。
- 已知边界：`/search` 使用 `Q.search + with_final(alpha=0.0)` 并仅按 sha1 去重；作业3 使用 simhash+jaccard `dedupe`、`clean_top` 与 `alpha=0.2`，集合与排序口径不同。
- 哈希：`rag/h7_3/SHA256SUMS` 三项 `3/3`；全仓当前基线 `382+3=385`，实测 `40` 份清单 `385/385`（目标 383 与现状不符，未删历史项）。
- 复跑：`~/search3_venv/bin/python rag/h8/h8_dev018.py`；`(cd rag/h7_3 && sha256sum -c SHA256SUMS)`；全仓按各目录 `sha256sum -c SHA256SUMS` 复验。
