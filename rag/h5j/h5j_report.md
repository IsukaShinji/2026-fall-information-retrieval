# H5j 报告（2026-11-24）
**结论**：功能 PASS；相对年跨词与 run.sh judge 覆盖均已修复，回归不变；收工清单见 `h5j_shutdown.md`，其中 Windows Edge 进程受 WSL interop 故障影响未完全关闭。
- 相对年：先把 `TIME_UPPER_RE` 区间 mask 再跑相对年；`去年发布的2020年以前规定` → `historical_upper/2020`，`去年报到之前` → `historical_upper/2025`，2025 不再顶掉 2020。
- run.sh：新增 `PRE_JUDGE_KEY/PRE_JUDGE_BASE/PRE_JUDGE_MODEL` 暂存恢复；探针实测 `RAG_LLM_JUDGE_MODEL/BASE/API_KEY` 三变量覆盖均生效，`.env` 不还原。
- 单测：`27/27`（H5f 25 条 + 跨年相对年 + run.sh 覆盖）；`h5j_unit.json` 无失败项。
- 回归：dev doc17 `14/17`、hit_all `11/17`、MRR `0.5294`；all18 `14/18、11/18、0.5`；F0 四题一致；时间专项 10/10 与 H5i 完全一致（`h5j_dev_eval.json`、`h5j_time_cases.json`）。
- 哈希：`rag/` 下 36 份 SHA256SUMS、356 个条目重算并校验 `356/356`；明细 `h5j_hashes.json`；`current` 与运行副本 server 同 `460e6890…`，index 同 `6d8aa1d8…`。
- 清理：项目与运行区 `__pycache__` 已清零；`rag`、`~/search3_work/rag` 下 `.tmp/.part/.swp` 为 0；8765/8766/9222–9224 无监听。
- 数据：doc/para/sidecar mtime 分别保持 `2026-11-14 19:47:11`、`2026-11-20 23:10:13`、`2026-11-24 13:43:49`，均早于 H5j 开始时间。
- 失败原样：WSL interop socket 缺失（`/run/WSL` 空），Windows `taskkill` 不可用；`h5i_edge_profile`、`h5i_edge_profile3` 删除时被运行中进程锁定，未完全清理。
- 未改：×0.8、current 阈值、排序公式、prompt/judge prompt、索引/sidecar；未读 `queries_test.jsonl`。
- 复现：`~/search3_venv/bin/python rag/h5j/h5j_unit.py`；`... h5j_time_cases.py`；`... h5j_f0_check.py`；`... rag/h2/h2_eval.py --out rag/h5j/h5j_dev_eval.json`。
- 复现续：`RAG_LLM_JUDGE_MODEL=h5j-override-model bash rag/current/run.sh`（配合 `h5j_env_probe.py` 验证覆盖）；全局哈希用 `python3 rag/h5j/h5j_rehash.py --write`。
- 状态：功能交付完成；8765/8766 已关闭；WSL 可关闭，但 Windows 侧 Edge 需人工确认（见 `h5j_shutdown.md`）。
