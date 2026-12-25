# H28 报告：judge 耗时结构与可优化点（只读）

结论：推荐①并行 3 路，但必须配套取消第二次重试才能把最坏从 60s 压到 30s；②20s 会把历史 >20s 的 6.36% 变成 degraded，③丢覆盖，均不优先。
- 结构：judge 是单批一次请求；`LLM_TIMEOUT=30s`，URL/超时重试 1 次，最坏 60s；无逐 claim 串行。
- dev-018：8 claims，字符 `[62,23,35,40,57,52,35,30]`；10 pairs，judge 输入 4,232 字符；本次 9.99s；历史 n=18，p50 14.02s，max 48.18s。
- test-010：9 claims，字符 `[66,24,56,26,71,55,24,12,35]`；9 pairs，judge 输入 17,508 字符（9 个 pair 重复同一段 1,836 字证据）；本次 27.69s 已贴近 30s；历史 n=13，p50 16.22s，max 60.53s（20:33:46 一次 `degraded/verification_unavailable`）。
- 耗时主因是证据体积与供应商尾部，不是 claim 数：两条 claim 总字符接近（334 vs 369），judge 输入 4.2k vs 17.5k，耗时 10.0s vs 27.7s。
- `d0_access.jsonl` 的 220 条 judge_ms：p50 3.09s、p95 22.81s、max 60.67s；>20s 14/220（6.36%）、>30s 6/220（2.73%）、≥60s 3/220；日志无 claims 字段，claims 由本次 `/ask` 响应回填。
- 并发：`Server(ThreadingHTTPServer)`、`daemon_threads=True`，每 `/ask` 独立线程；`call_llm`/`verify_answer` 只用局部状态，无共享连接或 judge 锁，`LOG_LOCK` 只锁日志追加。
- ①并行 2–3 路：本地最坏仍 60s（重试未变）；供应商并行时 ≈max(单批)，串行/限流时 2 路 120s、3 路 180s；覆盖不降，成本与分片失败风险上升。
- ②30→20s 不重试：最坏 20s，覆盖不降；按历史 6.36% 会超过 20s，degraded 概率上升。
- ③只校验前 3 条：仍只有 1 次请求，请求量不降；dev-018 pairs 10→5、输入 −45.5%；test-010 9→3、输入 −66.3%；覆盖仅 3/8、3/9。
- 结论落地：优先①并行 3 路并按 evidence 分组，同时取消第二次重试（30s 硬上限）；若不允许改重试，①只能降中位、不能消除 60s 尾部。
- 产物/复跑：`rag/h28/{h28_judge_profile.json,h28_live.json,h28_capture.py,h28_profile.py,SHA256SUMS}`（历史统计含 H28 采样各 1 条）；起服后跑 `h28_capture.py`，再跑 `h28_profile.py`。
- 红线：未改 server/prompt/judge/索引；未读 queries_test.jsonl；8765 已关闭。
