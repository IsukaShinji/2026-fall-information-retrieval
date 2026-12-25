# H30 报告：生成保留 1 次重试、judge 不重试
结论：重试已拆分。生成在 5xx/超时上最多重试 1 次，judge 固定 0 次；本地 mock 首次 500、第二次 200 成功。
- 代码：`call_llm(..., retries=0, with_attempts=False)`；默认仍返回二元组兼容旧脚本，内部 `call_llm_with_attempts` 返回 `(content,error,attempts)`。
- attempt 轨迹：每次含 `attempt/http_status/elapsed_ms/error`；`/ask` 响应与访问日志同时记录 `generation_attempts`、`judge_attempts`。
- 生成：`/ask` 传 `retries=1`；本地 mock `[500,200]`，attempt 1 13.139 ms、attempt 2 0.754 ms，最终成功。
- judge：`verify_answer` 传 `retries=0`；本地 always-500 仅 1 次请求，`http_500` 不重试。
- test-010：answered、9 claims、5 citations、generation 5.939 s/1 attempt、judge 10.484 s/1 attempt；本轮未撞 30 s 尾部，也未出现 60 s 回升。
- 说明：本次 test-010 未复现 H29 的 30.30 s degraded；`retries=0` 的 30 s 截断路径由 mock 与代码分支验证，失败原样记录，不伪造降级。
- 回归：dev doc17 hit_any `14/17`、hit_all `11/17`、MRR `0.5343`；时间专项 `10/10`；F0 `4/4`；demo `8/8`、状态差异 0；8766 坏 base_url 为 `degraded/model_unavailable`。
- 边界：本次只改调用重试策略与 attempt 元数据；AND/OR、时间 ×0.8、实体冲突 ×0.8、current 阈值、排序公式、prompt/judge prompt、索引、sidecar 均未改。
- 产物：`rag/h30/{h30_retry.json,h30_dev_eval.json,h30_time_cases.json,h30_f0_check.json,demo_final.json,demo_final.md}`。
- 复跑：`~/search3_venv/bin/python -B rag/h30/h30_retry.py --live`（需 8765）；`h30_time_cases.py`；`h30_f0_check.py`；`h30_demo.py`（需 8765/8766）。
- 哈希：current 与 h30 清单重算后复验；全仓口径以 `rag/EVIDENCE.md` 为准。
