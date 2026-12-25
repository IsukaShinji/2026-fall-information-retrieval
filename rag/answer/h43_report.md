# H43 报告：同哈希证据与缓存
结论：server 哈希、demo、runtime、文档与缓存项完成；去重 support 实测 `57/57`（与 H42 曾记 `56/56` 相差 1 对）；H44 解绑顶层文档后 g1 `10/10`。
去重：重跑并覆盖 `rag/answer/h41_dedupe.json`；server `3d436cd1…`、support `57/57=1.0`、重复对 `18→0`、answered citations 均 `5`；复跑 `set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/h41_dedupe.py`。
demo：`rag/answer/h42_demo.json`，server `3d436cd1…`、`8/8`、状态差异 `0`、test-007 首条 `2021-09-06`、8766 `degraded/model_unavailable`；复跑先起 8765/8766，再以 `python -B` 调用 `rag/h6/h6_demo_run.py` 并落盘。
runtime：`rag/g1/eval_out_skip_e2a/SHA256SUMS.runtime` 为 `3/3`；复跑 `(cd rag/g1/eval_out_skip_e2a && sha256sum -c SHA256SUMS.runtime)`。
缓存：`工具/__pycache__` 与 `工具/search3/__pycache__` 已删；全仓 `__pycache__=0`、临时文件 `0`；复跑 `find . -type d -name __pycache__ -o -type f \( -name '*.tmp' -o -name '*.part' -o -name '*.swp' \)`。
文档：EVIDENCE/README/SUBMIT/STOP 已各补 H42 句；交接说明第 4 行改为 `§39–§77`；复跑 `rg -n 'H42.*3d436cd1|§39–§77' rag/EVIDENCE.md rag/README.md rag/SUBMIT.md rag/answer/STOP.md 项目文档/期末RAG_交接说明_20261124.md`。
清单：未改代码；current `7/7`；H44 删除 g1 对 README/EVIDENCE/SUBMIT 的绑定并加注释，g1 自身 `10/10`。
差异/状态：去重 support 比 H42 记录多 1 对，属生成波动；服务已停，监听端口无；只做 H43，结束。
