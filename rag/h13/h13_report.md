# H13 报告（2026-11-25）

**结论**：入口切到 current，启动校验补齐；h7_3 `29/29`、demo `8/8`、`/ask` `6/6`、400 全过；Edge 实机因 WSL interop 失效未跑，已留档。
- 入口：`bash rag/run.sh --port 8765` → `/health` `h11_2-20261125`、doc `544,615`；入口仅转调 `current/run.sh`，`--port/--date`/warmup/judge 全保留。
- 启动校验：缺 doc 索引 → exit `3`；`run_warmup` 外层不再吞异常。
- H7.3：单测 `29/29`、用例 `6/6`，结果写 `rag/h13/h13_h7_3_*.json`。
- demo `8/8`：状态与 G2 零差异；test-007 首条 `2021-09-06`；8766 `degraded/model_unavailable`。
- `/ask` 6 条全终态：dev-001/003/018 answered、dev-019/case6 refused、case1 answered（首两条 `2022-09-19`）；case6 `future_query_answered=false`。
- 400：`/ask` 与 `/search` 对 `!!!`/`___` 均 `400`；前端 DOM harness 两例 pass。
- Edge：`powershell.exe`/`cmd.exe` 均报 `UtilBindVsockAnyPort:307 socket failed 1`，实机 8 条与三态未跑；前端哈希仍 `6d8aa1d8…`，H5h/H5i 归档为证。
- 文档：MANIFEST/交接/数据卡/README/EVIDENCE/SUBMIT 已同步；server `9fca8b2b…`（H11.2 基线 `7f54bf14…`）。
- 哈希：current `6/6`；全仓 `48` 份清单、`440` 条有效、`440/440` OK、注释 `1`。
- 复跑：`$PY rag/h13/h13_h7_3_checks.py`；`.../h13_demo8.py`；`.../h13_ask6.py`（`$PY=~/search3_venv/bin/python`）。
- 入口复验：`bash rag/run.sh --port 8765`；哈希：`find rag -name SHA256SUMS -execdir sha256sum -c SHA256SUMS \;`。
- 未改检索/时间/实体/prompt/judge/索引/sidecar；未读 test。
