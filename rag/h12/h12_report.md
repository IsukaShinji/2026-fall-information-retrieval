# H12 报告（2026-11-25）

**结论**：缓存已清零，全仓 46 份清单共 422 条有效条目，422/422 OK，注释 1 条，口径已统一。
- 清理：删除 `rag/h2`、`rag/h5c`、`rag/h5f`、`rag/h7_3` 及项目 `crawler/工具`、运行区 `rag/c0/c0_5` 的 `__pycache__`；全仓 `.tmp/.part/.swp` 为 0。
- 哈希：复验时 46 份清单、422 条有效、422/422 OK、注释 1 条；归档 h12 后为 47 份/423 条（`rag/h7/SHA256SUMS` 第 10 行，保留）。
- 文档：`h11_2_report` 的 `423/423` 已改为 `422/422`（有效条目，注释行 1）。
- 收口：server `7f54bf14…`、`warmup_terms.txt` `5f03a9f5…`、index `6d8aa1d8…`，项目与运行副本均一致。
- 三库 mtime 未变：doc `2026-11-14 19:47`、para `2026-11-20 23:10`、sidecar `2026-11-24 13:43`；8765/8766 无监听，WSL 可安全关闭。
- 复验：`find rag -name SHA256SUMS -execdir sh -c 'grep -vc "^#" SHA256SUMS >/dev/null; sha256sum -c SHA256SUMS --quiet' \;`；清理检查：`find . -name __pycache__ -o -name '*.tmp'`。
- 未改 server/前端/索引/sidecar/JSONL；未读 test。
