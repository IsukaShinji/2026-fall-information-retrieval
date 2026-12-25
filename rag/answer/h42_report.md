# H42 报告：S1–S7 收口
g1 于 H44 解绑三条顶层文档，现为 10/10；本报告 13/13 为 H42 当时值。
结论：全部通过；仅将去重补足循环 `break` 改 `continue` 并升 VERSION，检索/排序/prompt/judge/索引/sidecar 未改，未读 `queries_test.jsonl`。
S1/S2：VERSION `h41-20261128`；server `3d436cd1…` 双份一致，static `31ece41c…`；校验 `rg -n "ASK_DEDUPE_MAX_DOCS|^VERSION" rag/current/server.py && sha256sum rag/current/server.py ~/search3_work/rag/app/server.py`。
S3/S4：MANIFEST 与 8 份主文档已同步 H41；旧哈希仅在“沿革”句；体积统一写“rag/ 约 62.8 MiB，精确值以 `du -b rag/` 为准”。校验 `rg -n '精确值以 .*du -b rag/' rag/SUBMIT.md rag/h40_report.md`。
S5：current `7/7`、g1 `13/13`；复跑 `(cd rag/current && sha256sum -c SHA256SUMS); (cd rag/g1 && sha256sum -c SHA256SUMS)`。
S6 demo/eval：demo `8/8` 终态、状态差异 `0`，8766 `degraded/model_unavailable`；eval.sh `48/48`、E2a “test frozen”；复跑先起 8765/8766，再 `~/search3_venv/bin/python -B rag/h6/h6_demo_run.py` 与 `bash rag/current/eval.sh --skip-e2a`。
S6 回归：dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`；复跑 `set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/h41_dedupe.py`。
S6 H41 重跑：answered `16/18`、support `57/57=1.0`（H43 实测；H41 记录 `49/49`，属生成波动）、同文重复对 `18→0`、answered citations 均 `5`；无门槛失败。
S7：缓存/临时文件 `0`、监听端口无；失败项：无；只做 H42，做完停。
