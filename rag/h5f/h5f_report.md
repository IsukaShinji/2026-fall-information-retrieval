# H5f 报告（2026-11-24）
**结论**：核心回归 PASS；25/25 构造用例、dev、时间专项、6 条 `/ask` 与前端五项均通过；`eval.sh` 因无跳过 E2a 的开关，按红线未执行。
- 边界：标题命中文档不再被 upper/lower 二次降权；upper/lower 与 explicit 窗口无交集时跳过边界过滤，只按点年份重排。
- 单测：`25/25`；`2015年以前2022年的变化` 只降 2022 窗口外，`2022年以前2021年的变化` 的标题 2021/发布 2023 文档不降。
- dev：baseline `14/17, 11/17, 0.5147`；H5f `14/17, 11/17, 0.5294`；all18 `14/18, 11/18, 0.5`；F0 四题一致。
- 时间专项：10/10 top-5 与 H5e 完全一致；case5/case6 保持，case6 `future_guard=true/changed=false`。
- 前端：无头 Edge 实开 8765；badge 4×5 年 + 1×12 年，answered/refused/degraded、`[n]` 高亮、模式切换全过；375px `bodyWidth=375` 无溢出。
- `/ask`：6 条均有终态；dev-001/dev-003/dev-018/case1 answered，dev-019/case6 refused；均 5 citations；case6 `future_query_answered=false`。
- `/ask` 耗时：10.7/8.3/25.0/2.6/8.1/2.2 s；case6 reason=`generator_insufficient`。
- eval.sh：`rag/eval.sh` 仅直接 `exec g1_eval.py`，无 `--skip-e2a`/非 test 开关；按任务红线未硬跑，E2a 未重算，未读 `queries_test.jsonl`。
- 未改：×0.8、current `<2020`、排序公式、prompt/judge/索引/sidecar/前端。
- 双份哈希：`rag/current/server.py` 与运行副本同为 `7994d351…`；`current/SHA256SUMS` 已重算。
- 复现：`~/search3_venv/bin/python rag/h5f/h5f_unit.py`；`~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5f/h5f_dev_eval.json`。
- 复现续：`~/search3_venv/bin/python rag/h5f/h5f_ask6.py`（需 8765）；`powershell.exe -NoProfile -ExecutionPolicy Bypass -File rag/h5f/h5f_ui_check.ps1`。
- 失败：`eval.sh` 缺非 test 开关，非 test 分支未通过该入口重算；其余无失败。
