# H46 报告：核心函数注释
结论：两批注释完成，仅新增 docstring/注释与空行；未改任何执行语句、常量、正则或顺序。
第一批：`fast_query`、`retrieve_for_ask`、`time_doc_info`、`entity_tree_doc_info`、`apply_list_time_factors`、`split_claims`、`verify_answer`、`handle_ask` 共 8 个函数。
第二批：`handle_search`、`/page` 路由、`/archive` 路由、`handle_archive`、`warmup_vocab_cache`、`call_llm` 共 6 项；`handle_page` docstring 随 `/page` 项补齐。
证明：`py_compile` 通过；tokenize 去除注释/docstring/布局 token 后 `22049=22049`，逐 token 完全一致；详见 `rag/answer/h46_diff_proof.json`。
服务：8765 `/health` 200；单条查询 HTTP 200、返回 5 条；未重跑评测。
哈希：server `3d436cd1…` → `c205322a…`，运行副本一致；MANIFEST 已改 server 行。
清单：因 MANIFEST 自身被 current/SHA256SUMS 绑定，实际同步更新 `server.py` 与 `MANIFEST.md` 两行，current `7/7`；g1 与其他阶段未动。
状态：已清理比对基线，缓存/临时文件 0；只做 H46，结束。
