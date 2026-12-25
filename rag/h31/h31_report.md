# H31 报告：归档瑕疵修复 + 20 条输入鲁棒性
结论：H30 证据已对齐，h30/h26 demo 标题已修正，0 字节日志已删除；20 条查询的 `/search` 与 `/ask` 全部有终态，无 5xx、无崩溃。
- H30 对齐：第 5 行 mock 改 `13.139/0.754 ms`；第 7 行改 `9 claims / generation 5.939 s / judge 10.484 s`，与 `h30_retry.json` 一致。
- demo：`rag/h30/demo_final.md` 改为 H30 + `h30_demo.py`；`rag/h26/demo_final.md` 改为 H26 + `h26_demo.py`；清理 `rag/h30/h30_8765.log`（0 B）。
- 查询集：20 条覆盖空格、全角空格、全角引号、换行/制表符、100 字、超短、纯数字/英文、中英混合、5 类纯符号、URL、邮箱、emoji、20 位数字。
- `/search`：`15` 条 200、`5` 条 400；`/ask`：`15` 条 200、`5` 条 400；400 仅出现在 `!!!`、`???`、`___`、`——`、`……`。
- `/ask` 终态分布：answered `5`、degraded `3`、refused `7`、纯符号 400 `5`；全部响应可解析，无连接异常。
- 空格/全角/引号/换行/制表符 6 条：`/search` 与 `/ask` 均 200，且离线同管线 `fast_query` 的 `used` 非空。
- 长输入：100 字 query 与 20 位数字均 200；URL、邮箱、emoji、`RAG`、`2026` 均 200，未触发 5xx。
- 回归：dev doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；时间专项 `10/10`；F0 `4/4`；demo `8/8`、状态差异 0。
- 产物：`rag/h31/{h31_robust.json,h31_dev_eval.json,h31_time_cases.json,h31_f0_check.json,demo_final.json,demo_final.md}`。
- 复跑：先起 8765，再 `~/search3_venv/bin/python -B rag/h31/h31_robust.py`；回归依次 `h31_time_cases.py`、`h31_f0_check.py`、`h31_demo.py`（需 8766）。
- 红线：未改检索/排序/prompt/judge/索引/sidecar；未读 test/HTML；未写 /mnt/e 外部路径。
