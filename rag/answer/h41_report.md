# H41 报告：跨引用分号、前端 100 秒与镜像去重
本报告为 H41 当时实测（support 49/49）；h41_dedupe.json 已于 H43 用 3d436cd1 覆盖，最新数字 57/57 见 h43_report。
结论：3 处硬伤已修；镜像去重通过，answered、support、时间与 F0 均未退化。
哈希/体积：`rag/g1/SHA256SUMS` 三条已重算并 13/13 OK；体积口径为 `rag/` 约 62.8 MiB，精确值以 `du -b rag/` 为准。
前端：`/ask` AbortController `90000→100000`，文案“最长约 100 秒”；后端最坏约 91 s，留 9 s 余量。
分号：`A；B。[1]` 保持 1 claim；`A[1]；B[2]` 切成 2 claim；普通分号不再误断。
去重：`retrieve_for_ask` 仅按不同 sha1 的 simhash≤10 + 正文 Jaccard≥0.8 跳镜像，原排序/打分不变；不足 5 条从 top-50 顺延。
A/B：dev 24 题；同文重复对 `18→0`（-100%）；移除候选 `19` 次；answered `16/18`，support `49/49=1.0`，answered citations 全部为 5。
judge 覆盖：`22/48`（去重前 `23/48`，-1；不是门槛项，原样记录）。
回归：dev doc17 `14/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`。
门槛：`answered≥16`、重复对下降≥50%、support 不掉、citations=5、时间与 F0 不变，全部 PASS。
版本/镜像：server `3f8de0a3…`、index `31ece41c…`；项目与 `~/search3_work/rag/app` 同哈希。
复跑：起 8765 后 `set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/h41_dedupe.py`；`(cd rag/g1 && sha256sum -c SHA256SUMS)`。
