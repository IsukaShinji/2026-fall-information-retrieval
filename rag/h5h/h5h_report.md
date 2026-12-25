# H5h 报告（2026-11-24）
**结论**：PASS；judge 地址、超时预算、启动校验、空查询、eval 输出保护与前端边界全部落地，语义与排序回归不变。
- judge：`call_llm(base_url=...)` 使用实际 judge 地址；`verify_answer` 传 `JUDGE_BASE or BASE`，独立性按请求地址判定；单测实际 URL 为 `judge.example/v1/chat/completions`。
- 超时：后端单次 `30s`、重试 1 次；最坏 `120s + 检索`，前端 `/ask` AbortController `150000ms`，页面注明“最坏约 2 分钟”。
- 启动：`--date` 默认 sidecar；缺失时打印路径并 exit `4`；`run.sh` 显式传 `--date "$DATE"`，缺 date 也 exit `4`；日期读取异常改为 stderr 输出。
- 空查询：纯符号 `！！！？？？` 的 `/search` 与 `/ask` 均为 `400 bad_request`，消息“查询无有效词项”，无 `MATCH ''` 503；正常查询仍 200。
- eval：`--skip-e2a` 未给 `--out-dir` 时写 `rag/g1/eval_out_skip_e2a`；实测 48/48，原 `g1/eval_out/summary.json` 哈希与 mtime 未变。
- 前端：`maxYear` 限 2000–2026 且前后非数字；refused 切搜索同步 `?mode=search&q=...`；`/health` 为 `h5h-20261124`。
- 单测：H5f 语义 `25/25`，H5h 新增 `7/7`（空计划、judge 地址、verify 传址、独立性、exit 4、eval 目录、版本）。
- 回归：dev doc17 `14/17`、hit_all `11/17`、MRR `0.5294`；all18 `14/18、11/18、0.5`；F0 四题一致；时间专项 10/10 不变。
- 前端/API：三态、4×5 年 + 1×12 年 badge、`[n]` 跳转、模式切换、refused URL、375px 全过；`/health 200`，空 `/search`/`/ask` 均 400，正常查询含日期四字段。
- 未改：×0.8、current 阈值、时间语义、排序公式、prompt/judge prompt、索引、sidecar；未读 `queries_test.jsonl`。
- 哈希：`rag/current/server.py` 与运行副本同为 `d72f58fa…`；前端同为 `9a34df56…`；current/g1 SHA256SUMS 校验通过。
- 复现：`~/search3_venv/bin/python rag/h5h/h5h_unit.py`；`h5h_api_check.py`；`h5h_ui_check.ps1`；`h2_eval.py --out rag/h5h/h5h_dev_eval.json`；`g1_eval.py --skip-e2a`。
- 失败：无；8765 已关闭，E2a/test 未跑。
