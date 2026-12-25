# H32 报告：G2/H31 尾差 + 50 条分层相关性抽样
结论：50 条搜索全部 200 且各返回 5 条；top-1 overlap 为 yes `32`、partial `9`、no `9`，异常 9 条，未超过 15 条门限。
- 抽样：固定种子 `20261127`；招生报名/课程培养/时间通知/超语料/复合长句各 10 条，来源混合 dev、时间专项、实体用例、manifest 标题与构造负例。
- 自动判：每条记录 top-5 的 title/url/page_class/year 与 `overlap`；中心词取线上同管线 `fast_query` 的 `used` 去掉泛词，`≥50%` 命中为 yes、部分为 partial、零命中为 no。
- 搜索：50/50 为 HTTP 200、结果数均 5；无 5xx；top-5 中 no-overlap 文档共 `57` 条。
- 异常：`9` 条（招生 1、培养 1、时间 1、超语料 5、复合 1）；清单见 `rag/h32/h32_anomalies.md`，供人工判排序问题或语料缺口。
- ④ 超语料拒答：`10/10 refused = 100.00%`；answered `0`、degraded `0`、citations 命中但生成端均拒答。
- ⑤ 复合长句 top-1：yes `8/10 = 80.00%`，partial `1/10`，no `1/10`（`历年统计与大数据研究院硕士复试报到安排有什么变化？`）。
- 尾差：`rag/h31/demo_final.md` 已改 H31 + `-B rag/h31/h31_demo.py`；G2 §11 补 H31 的 `15×200/5×400`、3 条 degraded 为 judge 30 s 上限、`589/589`。
- 产物：`rag/h32/h32_sample50.json`（50 条明细）、`rag/h32/h32_anomalies.md`（9 条人工清单）。
- 复跑：先起 8765，再 `~/search3_venv/bin/python -B rag/h32/h32_sample50.py`；异常表由同一 JSON 生成。
- 红线：未改检索/排序/prompt/judge/索引/sidecar；未读 test/HTML；未写 /mnt/e 外部路径或 /tmp。
