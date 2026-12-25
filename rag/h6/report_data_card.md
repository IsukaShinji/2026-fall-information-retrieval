# H6 report data card

| 项 | 数字 | 出处 |
|---|---|---|
| H0 随机层 high | `993/2,000 = 49.65%`；Wilson95 `47.46%–51.84%` | `rag/h0/h0_stats.json`；`rag/h0/h0_report.md`；`项目文档/期末项目_任务板块.md §39` |
| H1 全量 high（v1 候选级） | `296,030/544,615 = 54.36%` | `rag/h1/h1_stats.json`；`项目文档/期末项目_任务板块.md §39` |
| H1 内容页 high | `242,329/364,288 = 66.52%` | `rag/h1/h1_stats.json`；`项目文档/期末项目_任务板块.md §39` |
| H1 none | `237,961/544,615 = 43.69%` | `rag/h1/h1_stats.json`；`项目文档/期末项目_任务板块.md §39` |
| H1 冲突 | `59,565/544,615 = 10.94%` | `rag/h1/h1_stats.json`；`项目文档/期末项目_任务板块.md §39` |
| sidecar v2 | `544,615` 行；valid `304,073`（`55.83%`）；高置信选中 `290,096`（`53.27%`）；none `240,532`（`44.17%`）；suspect_future `10`；候选级 high `296,030`（`54.36%`，仅作候选统计） | `rag/h1_2/h1_2_stats.json`；`rag/README.md`；`rag/EVIDENCE.md` |
| 意图类别 | `explicit / historical_upper / since / current / relative / historical / none`；共 `7` 类；`historical = 历年/往年/历史上/更早/早于，不降权` | `rag/current/server.py`（`parse_time_intent`）；`rag/h5j/h5j_report.md`；`项目文档/期末项目_任务板块.md §43–§47` |
| 时间降权 | `×0.8` | `rag/current/server.py`（`TIME_FACTOR`）；`rag/h2/h2_report.md`；`项目文档/期末项目_任务板块.md §41` |
| 段落选择 | `cap=2` | `rag/current/server.py`；`rag/h5g/h5g_eval_out/para_level.json`；`项目文档/期末项目_任务板块.md §41` |
| 段落 scorer | `V2 answer-type 0.15` | `rag/h5g/h5g_eval_out/para_level.json`；`项目文档/全过程记录/13-期末RAG项目.md §100.4` |
| dev doc17 | hit_any `14/17`；hit_all `11/17`；MRR `0.5343` | `rag/h14/h14_dev_eval.json`；`rag/h14/h14_regress.json`；`项目文档/期末项目_任务板块.md §52` |
| 时间专项 | `10/10` | `rag/h14/h14_time_cases.json`；`rag/h14/h14_regress.json` |
| `/search` 时延（H11.2） | 热 P95 `421.275 ms`；冷 P95 `705.806 ms`（冷 `3/10` 超 500） | `rag/h11_2/h11_2_cold_warm.json`；`rag/h11_2/h11_2_report.md` |
| `/search` 压测（H10） | 150/150 HTTP 200；empty `0`；P95 `807.600 ms`；`26/150` 冷态超 500 | `rag/h10/h10_search_bench.json`；`rag/h10/h10_report.md` |
| `/ask` 冒烟 | `6` 条终态；case6 `refused` | `rag/h13/h13_ask6.json`；`rag/h13/h13_report.md`；`项目文档/期末项目_任务板块.md §48` |
| flash judge | B `0.541`；C `0.754`；D `0.418`；默认 judge 未更换 | `rag/h5i/h5i_judge_flash.json`；`rag/h5i/h5i_report.md`；`项目文档/期末项目_任务板块.md §51` |
| 已知限制：19xx 前端不对称 | 前端 badge `年份未知`；后端重排 `可用` | `rag/h5i/h5i_report.md`；`项目文档/期末项目_任务板块.md §51` |
| 已知限制：热缓存口径 | warmup `3`；query `20`；round `30` | `rag/h5g/h5g_bench.json`；`rag/h5g/h5g_report.md` |
| 已知限制：`/ask` 与 `/search` 管线分叉 | `/ask` 段落重排生效；`/search` 文档分 `BM25 × 时间因子` | `rag/h2b/h2b_report.md`；`项目文档/期末项目_任务板块.md §41` |
| 已知限制：语料缺口 | C 类无正文 `52,774` 页（`7.0%`） | `rag/README.md`；`项目文档/全过程记录/13-期末RAG项目.md §100` |

## H5 基线（热缓存口径，单列）

| 项 | 数字 | 出处 |
|---|---|---|
| `/search` 时延（H5g） | p95 `401.85 ms`；`20` query × `30` 轮；warmup `3`；超 `500 ms` 为 `0/600` | `rag/h5g/h5g_bench.json`；`rag/h5g/h5g_report.md`；`项目文档/期末项目_任务板块.md §49` |

## H7–H21 补记（2026-11-26）

| 项 | 数字 | 出处 |
|---|---|---|
| H7 实体约束 | 学历 `3` / 专业 `30` / 学院 `29`（H7 初版 `5/28/25`，H7.1–H7.3 收口后）；dev doc17 `14/17`、MRR `0.5343`；H7.3 单测 `29/29`、用例 `6/6` | `rag/h7/h7_report.md`；`rag/h7_3/h7_3_unit.json`；`rag/h13/h13_h7_3_unit.json` |
| H8 dev-018 边界 | `什么` df `53,070`；AND 命中 `21`；gold 不在 top-1000；去虚词后 gold 第 `51`，仍被 top-50 截断 | `rag/h8/h8_report.md`；`rag/h8/h8_dev018.json` |
| H9 候选池 A/B | A(50) doc17 `14/11/0.5343`；B(100) `13/10/0.5049`；时间专项 A `10/10`、B `3/10`；默认 `50` | `rag/h9/h9_report.md`；`rag/h9/h9_ab.json` |
| H10 `/search` 压测 | 150/150 HTTP 200；empty `0`；P50 `371.671 ms`；P95 `807.600 ms`；max `1316.075 ms`；`26/150` 超 500 | `rag/h10/h10_report.md`；`rag/h10/h10_search_bench.json` |
| H10 `/ask` 压测 | answered `9` / refused `11` / degraded `0`；P50 `4703.279 ms`；P95 `17553.438 ms`；超 60 s `0` | `rag/h10/h10_report.md`；`rag/h10/h10_ask_bench.json` |
| H11.2 冷/热 | 冷 P50/P95/max `470.961/705.806/743.368 ms`（`3/10` 超 500）；热 `335.756/421.275/444.225 ms`（`0/10`）；启动 `6.487 s` | `rag/h11_2/h11_2_report.md`；`rag/h11_2/h11_2_cold_warm.json` |
| H12 哈希口径 | 有效条目/注释行口径确立；清单校验见 `rag/EVIDENCE.md` | `rag/h12/h12_report.md` |
| H13 收口 | server `9fca8b2b…`（版本 `h11_2-20261125`）；demo `8/8`；`h13_ask6` `6/6`；清单校验见 `rag/EVIDENCE.md` | `rag/h13/h13_report.md`；`rag/h13/h13_verify.json` |
| H14 版本号 | server `cd155cb8…`、VERSION `h13-20261125`；同哈希回归 dev `14/17`、MRR `0.5343` | `rag/h14/h14_regress.json`；`rag/h14/h14_report.md` |
| H15/H16 文档收口 | H15 去数字化与指向修正；H16 将 G2 报告更新到 H14 口径；两目录补 SHA256SUMS | `rag/h15/h15_report.md`；`rag/h16/h16_report.md`；各自 `SHA256SUMS` |
| H17 来源链接 | `/page?sha1=` 在线优先、失败回 `/archive?sha1=`；dev-001 五条引用 4 存档/1 在线；art 404、www1 证书过期、cmst 200 | `rag/h17/h17_report.md`；`rag/h17/h17_links.json` |
| H18 信任边界 | `/page` 只信 sha1、仅 `ruc.edu.cn`/子域探测；`/archive` 无正文回退 doc 返回 200；HEAD 405/501 回退 GET；在线 TTL 600s、离线 60s；dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4` | `rag/h18/h18_report.md`；`rag/h18/h18_links.json`；`rag/h18/h18_regress.json` |
| H19 收工 | 完整 query answered/5 citations/3 claims；短 query 5 条含 3 条清史研究所漂移（输入导致）；demo `8/8`；清单校验见 `rag/EVIDENCE.md` | `rag/h19/h19_query_compare.json`；`rag/h19/h19_regress.json`；`rag/h19/demo_final.json` |
| H20 非确定性 | 短 query 与完整 dev-001 各 5 次；answered `10/10`、unsupported `0/10`；短 claims `8/7/8/8/8`、完整均 `3`；citations 均 `5`；引用集合 5/5 一致 | `rag/h20/h20_report.md`；`rag/h20/h20_repeat.json` |
| H21 日志与尾部 | 23:00–24:00 `/ask` 21 次：answered `11`、refused `7`（generator_insufficient `5` + unsupported_claim `2`）、degraded `1`、HTTP 400 `2`；单次 judge 最长 `26.691 s`；23:36:08 为纯符号 400 | `rag/h21/h21_report.md`；`rag/h21/h21_log_evidence.json`；`~/search3_work/rag/logs/d0_access.jsonl` L1372/L1382/L1389 |
| H24 实体树 | `15` 个父单位 / `70` 个去重节点 / `103` 条词项；content_page `exact 1.0 / 同院 0.7 / 其他 0.6 / 无单位 0.9`；短 query `/ask` 目标 2 段 + 清史 2 段，`/search` 目标 rank 1 | `rag/h24/h24_report.md`；`rag/h24/h24_phrase.json`；`rag/h24/h24_dev_eval.json` |
| H25 list_page 减半 | list_page `exact 1.0 / 同院 0.85 / 其他 0.75 / 无单位 0.95`；短 query `/search` 目标 rank 1、徐悲鸿 rank 5、清史 rank 8、日语 rank 6、企业家 rank 18/19；目标简章全库仅 1 条，`≥2` 未达成 | `rag/h25/h25_report.md`；`rag/h25/h25_phrase.json`；`rag/h25/h25_dev_eval.json` |
| H26 条件调参 | 2–4 名核实无关；content `同院 0.75 / 无单位 0.65`、list `无单位 0.8`；短 query top-5 为目标、徐悲鸿、优雅女子学堂、日语系、曲江；日语仍第 4，未达 `≥5 名之后` | `rag/h26/h26_report.md`；`rag/h26/h26_top5.json`；`rag/h26/h26_dev_eval.json` |
| H27 显式逻辑 | 8 条中 4 条 AND 与现状同 hits/top-10；OR 只扩召回，top-5 精度未同步；结论不上线 | `rag/h27/h27_report.md`；`rag/h27/h27_logic_compare.json`；`rag/h27/h27_sample30.json` |
| H28 judge 画像 | 单批请求；220 条 judge_ms p50 `3.09 s`、p95 `22.81 s`、max `60.67 s`；>30 s `6/220=2.73%` | `rag/h28/h28_report.md`；`rag/h28/h28_judge_profile.json` |
| H29 多 root 豁免 | 双 root query 的 top-50 实体树 factors 全 `1.0`；单 root 仍 `1.0/0.75/0.6/0.65`；judge 去重试 | `rag/h29/h29_report.md`；`rag/h29/h29_multi_root.json`；`rag/h29/h29_judge.json` |
| H30 重试拆分 | 生成 `retries=1`、judge `retries=0`；mock `[500,200]`；test-010 answered、judge `10.48 s`/1 attempt；dev `14/17`、MRR `0.5343`、时间 `10/10`、demo `8/8` | `rag/h30/h30_report.md`；`rag/h30/h30_retry.json`；`rag/h30/h30_dev_eval.json`；`rag/h30/demo_final.json` |
| H31 输入鲁棒性 | 20 条：`/search` 与 `/ask` 各 `15×200 + 5×400`；400 仅纯符号；空格/全角/引号组 `used` 非空；无 5xx/崩溃 | `rag/h31/h31_report.md`；`rag/h31/h31_robust.json` |
| H32 分层相关性 | 种子 `20261127`；五类各 10 条；50/50 搜索 200/5 条；top-1 overlap `32 yes/9 partial/9 no`；异常 9；超语料拒答 `10/10`；复合 top-1 yes `8/10`；清单校验见 `rag/EVIDENCE.md` | `rag/h32/h32_report.md`；`rag/h32/h32_sample50.json`；`rag/h32/h32_anomalies.md` |
| H33 list_page/空标题 | list_page 时间 `0.9`、content `0.8`；空标题后置标“无标题”；H32-021/035 改善；dev `14/17`、MRR `0.5343`、F0 `4/4`、demo `8/8`；清单校验见 `rag/EVIDENCE.md` | `rag/h33/h33_report.md`；`rag/h33/h33_cases.json`；`rag/h33/h33_dev_eval.json` |
| H34 平均段长 | `avg_len=total/count`；`<80` 判 list_page；诊断早退清零；H32-021/035 保持；H32-008 均值 `171.2` 未改判，验收失败原样保留；dev `14/17`、MRR `0.5343`、F0 `4/4`、demo `8/8` | `rag/h34/h34_report.md`；`rag/h34/h34_cases.json`；`rag/h34/h34_dev_eval.json` |
| 已知限制：H32-008 `page_class` | 公告聚合页被误判为 `content_page`；H34 实测 `5` 段、`856` 字、均值 `171.2`，按 `<80` 规则仍未改判；验收失败原样保留 | `rag/h34/h34_cases.json`；`rag/h34/h34_report.md`；`rag/h32/h32_anomalies.md` |
| 已知限制：H32-048 单中心词 | 去泛词后只剩单中心词，`历年统计…复试报到` 召回漂移；本轮不修 | `rag/h33/h33_cases.json`；`rag/h32/h32_anomalies.md` |
| 阶段一终态（H65 冻结） | dev doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；answered `17/18`、support `1.0`（62–63 claims，随生成波动）；时间 `10/10`、F0 `4/4`、demo `8/8`、实体 `6/6`；50 条异常 `8`；`/search` 30 轮 p95 `287.74 ms`；server `3d4a4461…`、index `1faf72a2…`、current `7/7` | `rag/answer/h62_report.md`；`rag/answer/h61_final.json`；`rag/answer/h63_report.md`；`项目文档/期末RAG_交接说明_20261124.md §3.0` |
