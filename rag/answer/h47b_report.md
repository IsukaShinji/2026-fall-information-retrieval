# H47-B：实体树降权解除 16 字限制

结论：`/search` 实体树降权上限由 16 字放宽到 60 字，multi-root 豁免与全部系数未变；dev-001 的新闻学院通知由第 3 名压到第 5 名，gold 仍第 1 且 factor=1.0，其余 17 条 top-5 不变。

实现：`entity_tree_query_info`/`entity_tree_doc_info` 增加可选 `max_chars`；默认 60，`/search` 走默认。`/ask` 显式保留 16 字，避免长问句证据顺序被改写并保护既有时间/demo 路径；`ENTITY_TREE_ASK_MAX_QUERY_CHARS=16`。系数仍为 content `0.75/0.6/0.65`、list `0.85/0.75/0.8`，multi-root 仍全 1.0。

dev-001 `/search` 前后：

| 排名 | 旧 16 字路径 | 新 60 字路径 |
|---:|---|---|
| 1 | art 东方女子学堂招生简章（exact，1.0） | art 东方女子学堂招生简章（exact，1.0） |
| 2 | 徐悲鸿艺术学院“优雅女子学堂”（同院 0.75） | 徐悲鸿艺术学院“优雅女子学堂”（同院 0.75） |
| 3 | 通知公告 _新闻学院（其他 0.60） | 优雅女子学堂 2008 春季开学典礼 |
| 4 | 新闻学院（其他 0.60） | 曲江尔雅女子游学院揭牌/开学典礼 |
| 5 | 政坛轶闻 _清史研究所（其他 0.60） | 通知公告 _新闻学院（原 #3，压低至 #5） |

18 条 dev 中实际 top-5 变化仅 `dev-001` 1 条；原 #4 新闻学院、原 #5 清史研究所跌出 top-5。gold `01ac9e54…` 保持 #1、factor=1.0；旧 #3 通知 `e2501a34…` 新排名 #5。multi-root 命中 0 条。

回归：dev doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；F0 `4/4`；demo `8/8`、状态差异 0（8766 仍 `degraded/model_unavailable`）。时间专项 10/10 均产出；`/search` top-5 与最近 H34 基线 10/10 一致，`/ask` 保持原 16 字路径；与 H5E 的 6 条 ask 顺序差异为 H33/H41 后既有基线，非本轮新增。H47-A 静态页未改，哈希仍 `89951207…`，脚本语法检查通过。

哈希：server `c205322a…` → `52607305…`；项目与运行副本一致；`rag/current/SHA256SUMS` 7/7。无 8765/8766 监听，无缓存/临时残留。

证据：`rag/answer/h47b_dev.json`（完整 dev + 回归 + demo）、`rag/answer/h47b_case.json`（18 条逐条 top-5 差异）、`rag/answer/h47b_verify.py`。

复跑：`~/search3_venv/bin/python -B rag/answer/h47b_verify.py`；`~/search3_venv/bin/python -B rag/h7_3/h7_3_dev_eval.py --out rag/answer/h47b_dev.json`。
