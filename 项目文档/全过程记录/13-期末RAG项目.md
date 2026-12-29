# 13 — 期末项目：增强校园搜索 + RAG 问答（§100）

> 2026-11-22 初版收口；2026-11-29 追加 I0–I3 检索侧收口；2026-12-19 补记 §100.56（跨厂商 900 次校准复验、第 16 周封板交付与展示收口，取代 §100.55 中“跨厂商跳过”旧态）。覆盖期末选择 2 的全流程：A 边界、B 评测集、C 段落层、D 接口、E 评测、F 前端、G 交付。
> 口径优先级：`项目文档/期末项目_任务板块.md` §85；本篇只记录过程、数字与结论，不改口径。
> 与作业 3 的边界：作业 3 交付文档级检索（BM25 + PR），本篇不重跑、不改其提交件。

## §100.1 目标与起点

<a id="s100"></a>

期中承诺的成品是**一条单轮 RAG 证据链**，不是"再接一个 LLM"：

| 期中承诺 | 起点（2026-11-15） | 收口（2026-11-22） |
|---|---|---|
| 检索增强 | doc 级 BM25（title=3/body=1）+ log1p(PR)×0.2；top-10 0.82 ms | doc 级不变；新增段落层 3,821,423 段；段落 scorer = BM25 + answer-type 0.15、同文档 ≤2 段 |
| 可核验生成 | 无 | `/ask` 三态（answered/refused/degraded）、编号引用、claim 级逐句校验、降级 |
| 自动评价 | doc 级 nDCG/MAP | doc 级复报 + 段落 Recall/MRR + 支持率 + 双口径覆盖 + 拒答 + 300 对 κ |
| 产品 | 离线查询脚本 | `/search` + `/ask` + 单页前端 + `run.sh` / `eval.sh` |

起点资产（A 板块复核）：doc 索引 544,615 行 / 2,001,960,960 B；manifest 544,616 行（1 表头）；全局 PageRank 991,667 行（BOM 表头）；HTML 631,350 个文件 / 26,745,344,332 B；脚本 33 个。

## §100.2 A 板块：边界只读校验（2026-11-20）

- `quick_check=ok`；doc=fts=544,615；`body_len<50` 9,563；`title=''` 8,200（全表 count）。
- manifest 544,616 行 = 1 表头 + 544,615 数据；`content_missing=0`（引用既有 `manifest_full_verify.json`，未重算全表）。
- HTML 不重扫：引用 `html_copy_verify_final.json`（files/bytes/delta 全 0），另按每 27,231 行抽 1 个 sha1，20/20 与文件名一致；`~/search3_work/html` 非符号链接。
- 源文件 mtime 与 SHA-256 前后一致；证据 `~/search3_work/rag/asset_check_20261120.json`。

## §100.3 B 板块：评测集 48 条

- 候选池 71 条 answerable + 12 条拒答（B1）。机器校验全绿，但逐条复核发现 `quality=high` 不等于题面可用：至少 10 条的要点与题面不匹配（导航栏、乱码、活动总结、述职内容）。
- 初筛 36 条 answerable（四类各 9）+ 12 条拒答 = 48 条（B2）；dev 24 / test 24；拒答按 time_sensitive/personal/out_of_corpus/corpus_gap 分层。
- 硬规则：同 sha1 去重、8-gram Jaccard ≥0.8 复核；要点 2–4 个且逐字可定位；与 `test_queries.json` 168 条零重复。
- **test 只跑一次**，B 阶段之后任何调参都不许读 test。

## §100.4 C 板块：段落层

### C0：400 页试点 + 检索试点

- 切块器重写为按句边界流式切块，表格按行拆并保留前导句；单段 200–400 字，上限 2,000 字。
- 400 页（gold 18 / 边界 20 / 随机 362）→ 2,843 段；`empty=0`、`offset_mismatch=0`、`max_len=2,000`；边界 20/20 PASS。
- 修掉一个会丢正文的 bug：空 `<table>` 产生 `start=end=0` 的块，`cur_end` 被归零，已累积段落被丢弃；`chunk_blocks` 入口加一行空块过滤。修复后 10k 试点 `zero_para` 42→16（全为空正文）、空表丢字 104,097→0。
- doc recall@50 = 17/18；gold 文档内 top-5 = 14/17；全局 top-5（≤2 段/文档）= 12/17。失败：ranking 5、retrieval_miss 1，无抽取丢失。

### C0.5 / C1.0：scorer 选择

| 配置 | hit_any@5 | hit_all@5 | MRR@5 |
|---|---:|---:|---:|
| baseline cap=2 | 12/17 | 10 | 0.4853 |
| V2 0.15 cap=2/3/4 | 14/17 | 11 | 0.5147 |
| baseline cap=4 | 13/17 | 10 | 0.4971 |

- cap 不解释增益：V2 在 cap 2/3/4 下三项完全相同；baseline 放到 cap=4 也只到 13/17。
- 冻结 V2（answer-type 命中数 ×0.15，上限 0.30）+ cap=2；敏感性 0.15/0.25/0.35 = 14/13/13，只在 0.15 达标，记 provisional。
- dev-004/013 的证据段在 gold 内第 5 段，cap≥5 才可能救；未纳入冻结配置。

### C1.1 / C1.2：全量段落库

| 项 | 值 |
|---|---|
| eligible / 入表 | 535,052 / 535,052 |
| 段数 | 3,821,423（7.14/篇） |
| 失败 | 0 |
| 体积 | 8,947,134,464 B（8.33 GiB） |
| 耗时 | 1,097.8 s（18.30 min），487.4 docs/s |
| 校验 | empty=0；offset 写入 0 与全表 SQL 0；max_len=2,000；fts=paras；para_id max=count；quick_check=ok |
| 空正文 | 590 页（0.11%），单列，走 doc 级兜底 |

- 首次全量写入校验通过但全表 SQL 报 5,244 段不一致，定位为 3 篇含 NUL（SQLite `length/substr` 在 NUL 截断），按 doc 索引同口径换空格后重跑；只有第二次通过才 `os.replace`。
- 复验：doc recall@50 = 17/18；V2 0.15+cap=2 的 hit_any@5 = 14/17、hit_all = 11/17、MRR = 0.5147，与 C1.0 逐 query 一致。

## §100.5 D 板块：接口

### D0–D0.3：`/search` 与时延

| 版本 | 方案 | p50 / p95 | 结果 |
|---|---|---|---|
| D0 | 每条结果读 HTML 抽 snippet | 386.95 / 669.78 ms | 功能 PASS，p95 超 500 ms |
| D0.1 | snippet 改读 `para` 表首段 | 406.97 / 701.76 ms | snippet 降到 0.31 ms，瓶颈暴露在 `build_query` 的多次 `count(*)`（514 ms）与 FTS 排序（203 ms） |
| D0.2 | 去掉 200k 上限、OR 全词 | 736.09 / 1,521.81 ms | **失败**：参与 BM25 的词集扩大，9/10 条排序变化 |
| D0.3 | 保留 OR 高频词剔除 + LIMIT 探针 + FTS5 vocab 精确 df | 270.49 / 331.01 ms | PASS：p95 331 ms，10/10 URL/rank/score 与 D0 完全一致 |

D0.3 的关键是"语义不动、只换计数"：AND 用 `LIMIT 10` 探针；OR 用 `LIMIT 200001` 判断是否超 20 万，超则按 df 逐个剔除高频词；触顶词用 FTS5 vocab 精确取值，避免并列改变剔除顺序；df 缓存只缓存词频，不缓存结果。

### D1：`/ask`

- D1.1：top-5 证据段 → OpenAI 兼容 LLM（stdlib `urllib.request`，不装 `requests`）→ 编号引用；坏 base_url 返回 degraded，`/search` 仍 200。
- D1.2a：状态机 `answered|refused|degraded`；`insufficient`/空答案/无 `[n]`/`[n]` 越界 → refused；网络/HTTP/JSON 失败 → degraded。修正了 D1.1 把 `insufficient` 误标为 degraded 的语义错误。
- D1.2b：claim 按 `。！？；` 切分，`[n]` 一个编号一个 pair；词项守卫（jieba、去停用词、长度≥2）先过滤；批量 judge 输出 support/partial/contradict/unrelated；任一 claim 不支持 → refused/unsupported_claim；judge 超时/缺条 → degraded/verification_unavailable。
- D1.3：新增 `judge_independence`（self_judge / same_provider / cross_provider）；生成 `deepseek-flash`，judge `deepseek-v4-pro`，判为 `same_provider`，指标降权。

## §100.6 E 板块：评测

### E1a：离线复报

- doc 级与作业 3 一致（容差 1e-6）：dev 113 条 0.177076/0.182865（p=0.112289）；2025 73 条 0.288624/0.288533（p=0.966403）。两集难度不同，绝对值不横向比较。
- 段落级三分母：18 条 hit_any 14/18、hit_all 11/18、MRR 0.4861、要点 39/54；17 条（doc 命中）14/17、11/17、0.5147、39/51；14 条（C1 命中）14/14、11/14、0.6250、39/42。
- **检索层要点上限 39/54 = 72.22%**；失败：dev-018 retrieval_miss、dev-011 chunk_boundary、dev-004/013 ranking，extraction_loss=0。

### E1b：dev 答案级

| 指标 | 值 |
|---|---|
| answered | 15/18（83.33%），over_refusal 3/18（dev-004/011/013，均 generator_insufficient） |
| 拒答 | 6/6，under_refusal 0/6 |
| 引用支持 | 51/51 pair，micro=macro=1.0（judge deepseek-v4-pro，same_provider） |
| 覆盖（词项 / judge） | 26/54=48.15% / 25/54=46.30%；answered 子集 26/45 / 25/45 |
| 答案形态 | 2.867 claim/答案；长度 mean/p50/max = 121.9/81/444 字符 |
| 时延 | generation mean 2,105 ms；judge mean 3,611 ms、max 21,779 ms；total mean 6,924 ms、max 24,875 ms |

- 未超 72.22% 上限，`external_knowledge` 未触发；dev-018 在 gold doc top-50 miss 后由其他证据作答（10/10 支持、覆盖 2/3），单列 `gold_doc_miss_answered`。
- dev-005 是 answered 但覆盖 1/3，归 `generation_insufficient`（"答了但不完整"），不计入误拒。

### E2a：test 一次性

- 24 条全跑（18 answerable + 6 拒答）；11/18 answered、6/18 over-refusal、6/6 拒答、0 under-refusal、**1/24 degraded**。
- 引用 44/44 support；覆盖 14/49=28.57%（词项）、11/49=22.45%（judge），answered 子集 14/29、11/29；答案长度 mean 157.8 / p50 51 / max 931 字符。
- Wilson 95% CI：answer 11/18 [38.62, 79.69]；over-refusal 6/18 [16.28, 56.25]；拒答 6/6 [60.97, 100]；degraded 1/24 [0.74, 20.24]。
- test-011（client 60 s 超时、服务端 `BrokenPipeError`）单条 120 s 重试成功：10.93 s、5/5 support。**主口径不变**（11/18、degraded 1/24），补充口径 12/18 仅说明可恢复；分段 retrieval 2,577.8 ms、generation 1,940.3 ms、judge 6,409.4 ms。
- 60 s 超时未能复现，属偶发；"1/24 超 60 s"作为尾部延迟缺陷保留。

### E2b：人工 κ

300 项：A 引用 100、B 要点覆盖 102、C 三态 48、D 错配 50。

| 任务 | n | 一致率 | κ | 判定 |
|---|---:|---:|---:|---|
| A 自然引用 | 100 | 100% | 无定义 | 全 support、无方差，且中位 1.25 s/条过快，不作证据 |
| B 要点覆盖 | 102 | 81.37% | **0.634202** | 过门；judge 高精确低召回（covered 35/35 全对，19 条漏判） |
| C 三态 | 48 | 81.25% | **0.641791** | 过门；系统偏欠拒 |
| D 错配引用 | 50 | 80.00% | **0.516908** | 未过门；judge 偏宽（4 support→人工 1） |

- A+D 合并 κ=0.953808 已撤回：A 全正例会把合并值抬高，无解释力。
- B 的人工覆盖 54/102=52.94%，judge 35/102=34.31%，两栏并列。
- C 的 9 处分歧中 8 处为"系统 answered / 人工 should_refuse"，0 处反向；拆为 2 真时效缺陷（test-007 答 2021-09-30、test-008 答 11 月 16 日无年份）+ 2 标注口径冲突（test-010/012 明确问历史学年）+ 4 待核。
- B 的噪音要点：B-0044 是章节标题"（二）复试办法及要求"，B-0055 是操作提示"建议：电脑端登录填写"。

## §100.7 F 板块：前端与两项修复

- F0：`GET /` 单页（搜索/问答切换、结果卡、答案区、来源卡、三态、年份 badge）；原生 JS/CSS，无 CDN；375px 实测 `scrollWidth=375`，无横向溢出；引用 chip 可跳转高亮；三态用 dev-001 / dev-019 / 8766 坏 base_url 实测。
- F1 保留两项确定性修复：
  - gold 清洗：102 点中 11 条噪音（short_heading 1、operation_tip 2、footer 4、promo 4）；人工覆盖 54/102=52.94% → 47/91=51.65%，judge 34.31% → 38.46%；B-0067 记 `confirm=N` 不入分母。
  - 前端过期 badge：来源年份 <2024 显示"信息为 N 年前，可能已过期"；test-007 冻结回放 5/5 命中。
- F1 撤回项：prompt v2（注入当前日期 + 强制注明年份）是**回归**，三条证据：dev-010 同事实被拆成"陈述+复读"，judge 2/3→0/3；dev-018 每句"2017 年的问答显示…"，2/3→1/3；dev-011 由正确拒答改为答另一份通知的第一阶段（漏第二阶段与退课），0/3。`answer_rate 15/18→16/18` 的唯一增量是漏拒，不是改善。产物标 `failed_experiment / retracted / should_not_be_demoed`。

## §100.8 G 板块：交付骨架

- `rag/README.md`：定位、目录、数据位置、三行起服务、复验、已知限制。
- `rag/run.sh`：缺 env 报三个变量名 exit 2；缺索引/段落库报路径 exit 3；`--port` 透传；显式 env 可覆盖。
- `rag/eval.sh`：纯离线 59 项检查，约 3 分钟，`status=OK`、exit 0。
- `rag/EVIDENCE.md`：11 行"数字 | 文件 | 命令"，覆盖本篇所有关键数字。
- `rag/demo.md`：8 条演示（2 拒答 + 1 降级 + dev-001/018/test-007/test-010/dev-004），每条有预期状态、看点、风险。
- `rag/SUBMIT.md`：交 4.2 MB 代码/文档/证据；不交 8.33 GiB 段落库、2.00 GB 索引、631,350 HTML；重建入口 1,806.5 s 与 18.30 min。
- `rag/current/`：`server.py`、`static/index.html`、`run.sh`、`eval.sh`、`MANIFEST.md`、`SHA256SUMS`（5/5）；新 shell 用 `current/run.sh` 实测可起服务；`current/static` 取 f1 版（含过期 badge），f0 版无 badge。

## §100.9 收口实测（2026-11-22 10:00 首轮 + 10:15 G2 复测）

服务（当时用 `rag/g1/run.sh`，G2 后统一为 `rag/current/run.sh`）→ `http://127.0.0.1:8765/`，`/health` 返回 `doc_count=544,615`、`version=f1-20261121`、`prompt_version=v1`。7 条非降级 demo 逐条实测：

| qid | 实测状态 | 耗时（10:00） | 耗时（10:15 G2） | 备注 |
|---|---|---:|---:|---|
| dev-001 | answered | 10.3 s | 8.9 s | 3 句、5 条 citation |
| dev-018 | answered | 20.7 s | 11.5 s | gold doc miss 仍答对 |
| test-007 | answered | 7.3 s | 5.1 s | 答 2021-09-30，前端 badge 显示 5 年前 |
| test-010 | answered | 24.8 s | 14.2 s | 问历史学年，答同年份 |
| dev-019 | refused | 3.1 s | 1.6 s | generator_insufficient，保留 5 条证据 |
| dev-024 | refused | 1.9 s | 2.1 s | corpus_gap |
| dev-004 | refused | 3.8 s | 2.9 s | 已知 C1 排序失败导致的 over-refusal |

8 条全部与 `rag/demo.md` 预期一致；G2 复测含 8766 降级（2.6 s），`MISMATCH=0`。两轮时延波动 1.6–24.8 s，LLM 延迟不稳定，演示需 loading。

## §100.10 失败与负结果

1. **prompt v2 回归**：见 §100.7，已撤回。
2. **D0.2 时延优化失败**：删掉 OR 高频词剔除后 p95 升到 1,521.81 ms 且 9/10 排序变化；正确做法是"语义不动、只换计数"。
3. **引用支持的 judge 不可作主结论**：D 的 κ=0.516908 未过 0.6；A 全 support 无方差；只能报"错配假阳性 4/50 support、9/50 含 partial"。
4. **A 的人工标注不可用**：100 条全 support、中位 1.25 s/条，不能作为"引用正确"的证据。
5. **test 主口径含 1 条 degraded**：E2a 判 `conditional pass`，不判 PASS。
6. **时效欠拒**：2 条真缺陷（test-007/008），前端 badge 仅作确定性提示，存在 max-year 与无日期盲区；prompt 层修复失败。

## §100.11 已知缺口与将来工作

- **语料缺口**：C 类 52,774 条（7.0%）无正文；课程大纲页缺失；空正文 590 页；PDF 附件未解析。E1b 15/18 可答说明 HTML 对当前 48 条够用，但"课表/培养方案"类问题未验证。
- **检索层**：段落 hit_all 仅 11/17；dev-004/013 在第 5 段，cap≥5 未测；实体约束（口译/笔译）未做。
- **生成层**：答案偏短（mean 121.9 字符），覆盖不到检索层上限的一半；完整度与支持率的权衡未解。
- **评测层**：test n=24，CI 宽；D 的 judge 需换跨厂商或人工复核；C 的 4 条待核定性。
- **时效**：检索期时间过滤需要年份元数据与段落库重建，未做；当前只有前端 badge。
- **架构**：仍是 doc→para 两阶段 + BM25/scorer，无语义召回、无 cross-encoder；扩展开销与收益未测。

## §100.12 复现入口

```bash
bash rag/current/run.sh           # 起服务，默认 8765
bash rag/current/eval.sh          # 离线复算 59 项，约 3 分钟
```

- 数字与文件对应：`rag/EVIDENCE.md`
- 演示脚本：`rag/demo.md`
- 口径真值：`项目文档/期末项目_任务板块.md` §34
- 目录说明：`rag/README.md`；运行入口 `rag/current/`，`server.py` 来源 `rag/f1/`，d0/d1/f0 为历史快照

## §100.13 补记：上游要点质量与返工候选（2026-11-22）

- 结论：上游要点提取存在系统性问题，已列返工候选；**不影响 `/search`、`/ask` 与 8 条演示**——运行时只读检索证据与 claim 级校验，不读 gold `key_points`。
- 存档状态（2026-11-22）：d0/d1/e1/e2/f0/f1/current/g1/g2 九组哈希清单共 145/145 通过；G2 的 demo、报告与截图证据已补 `SHA256SUMS`。
- 证据一（候选池）：B1 的 71 条候选里至少 10 条题面与要点不匹配（B1-A-003/033/040/046/049/054/060 等），自动 `quality=high` 不能作为可用性判断。
- 证据二（gold 噪音）：B 类 102 点人工确认 11 条噪音（标题 1、操作提示 2、页脚 4、宣传语 4，占 10.8%），其中 7 条曾被标为 covered；清洗后人工 47/91、judge 35/91（`rag/f1/gold_noise_map.csv`、`rag/f1/gold_clean_metrics.json`）。
- 证据三（裁判）：B κ=0.634202（judge 判 covered 的 35 条与人工完全重合，19 条分歧全为漏判）；C κ=0.641791；D κ=0.516908 未过 0.6；A 无定义（`rag/e2/kappa_results.json`）。故 E1b/E2a 的覆盖率 26/54、25/54 只能作下限（`rag/e1/e1b_metrics.json`、`rag/EVIDENCE.md`）。
- 返工最小闭环：重抽 48 条 gold → 人工复核 102 点并重算 B κ（约 1–2 h）→ 用既有 answers 重算覆盖率（无需 LLM）；改 test 的 gold 会使 test 一次性口径作废，当前不做。
- 触发条件：把“覆盖率/完整度”作为主结论，或评阅追问 gold 质量；否则报告中明确写“覆盖率受 gold 质量限制”。

## §100.14 补记：时间元数据线 H0–H1.2（2026-11-22/24）

- **H0/H0.5/H0.6**：抽样与残差分析；时间事实以 H0.6 的 manifest 扫描为准（10,187 页=1.87%，日级最新 2026-10-14）。
- **H1**：全量 sidecar v1（544,615 行，high 54.36%，content_page 66.52%，冲突 10.94%）；13 条晚于 as_of 单列。
- **H1.1**：只读审计发现 B 的 22.83% 主要是 40 位 sha 里的 20xx 假年份；activisendtimes 60/60 为“发稿时间”；P2 在期刊主机是迁移日。
- **H1.2**：只读 `candidates_json` 重选，产出 v2：已选 304,083；2020 前 53.16%；valid 304,073 / suspect_future 10；全库净口径 17.25%→0.49%；cjjc 8 条 2027→2023-06-23；R3 拦 2,567 条迁移日。
- **page_class**：v1/v2 未逐行存（v2 只有 `host_class`）；H2 在检索候选上按需分类，不重扫全量 HTML。
- **H2/H2b 回填**：H2a 时 H2 未做；后续 H2/H2b 已完成。dev doc17 `14/17`、`hit_all 11/17`、MRR `0.5147→0.5294`；case 1 两条标题“2023年”、`pub_date=2022-09-19` 的推免文档在 `/ask` 与 `/search` 均列 1–2；`/search` overall p50 `317.63 ms` / p95 `474.31 ms`，3 条单查询 p95 超 500 ms（time-7 `637.92`、dev-005 `625.47`、dev-002 `513.98`）；时间重排只在 `/ask` 段落排序生效，`/search` 仅影响文档分，时间专项 case 2 退回基线；`/ask` LLM 端到端未测（无 key 返回 503）。
- 真值与产物：`期末项目_任务板块.md` §39、`rag/h1_2/`、`rag/EVIDENCE.md`；交接入口 `期末RAG_交接说明_20261124.md`。

## §100.15 补记：H 系列时间元数据与 H2a 展示（2026-11-24）

- **H0→H1.2 主线**：H0/H0.5/H0.6 建立抽样、残差与 manifest 时间事实；H1 产出 544,615 行 sidecar v1；H1.1 只读审计识别 sha 假年份、`activisendtimes` 语义与期刊迁移日；H1.2 仅重选 `candidates_json`，得到 sidecar v2（已选 304,083、valid 304,073、suspect_future 10）。口径与产物见 [`../期末项目_任务板块.md` §39](../期末项目_任务板块.md#s39) 与 `rag/h1_2/`。
- **2012 年修正应作为主结论**：v1→v2 的 2012 年计数从 15,569 降到 8,049（-48%），同年 2000–2010 各年增加 400–500，说明期刊迁移日被修正。`pre_2020` 从 164,201 降到 161,649、比例 53.55%→53.16% 不是回退：R3 守卫把 2,567 条“1990s→2012”的迁移日拦成无日期，它们原本不在 2020 前；报告不应只写 53.16% 而漏掉“2012 减半”。
- **H2 拆分**：H2a 只读 sidecar，为 `/search` results 与 `/ask` citations 增加 `pub_date/date_source/date_confidence/validity`，前端 badge 优先展示发布日期，不改排序、评分、证据选择、拒答或 prompt；H2b 条件化降权仍放到展示之后，并通过 dev 门 `hit_any@5 ≥ 14/17`。
- **test-007 日期口径**：该题当前 5 条 citation 的 sidecar 日期为 4 条 `2021-09-06`、1 条 `2014-09-19`；答案中的 `2021-09-30` 是正文里的申报截止日，不是 `pub_date`。因此 badge 可验证“2021 / 5 年前”，但不能把 sidecar 日期写成 2021-09-30。

## §100.16 补记：H2/H2b 时间意图与相对降权（2026-11-24）

- **H2**：`parse_time_intent` 纯正则/词典（explicit/relative/current/historical/none）；只对 top-50 文档降权 `0.8`；`list_page`、无日期、`suspect_future` 永不降权；`historical`/`none` 不动。dev doc17 仍 `14/17`，MRR `0.5147→0.5294`；all18 `14/18、11/18、0.4861→0.5`；失败仍 `004/011/013`（+018）。
- **H2b 标题年份优先**：explicit 时 title 年份先按 `intent.years` 精确命中，无精确命中再接受 `years±1`；命中即 in_window、不降权，否则按 pub_date。case 1 两条 `2022-09-19`、标题“2023年”的推免文档在 `/ask`、`/search` 均列 1–2；dev 仍 `14/17`、MRR `0.5294`。
- **工程修复（Gemini 审计）**：降权单位从“前 50 段”改为“top-50 文档全部段落”，消除第 51 段反超；`/search` 改为文档 BM25×时间因子，score/rank 单调；`page_class` 全局 LRU 5000 + 批量查 date/para；20 查询×30 轮 overall p50 `317.63 ms` / p95 `474.31 ms`，3 条单查询 p95 超 500 ms（time-7 `637.92`、dev-005 `625.47`、dev-002 `513.98`）；时间重排只在 `/ask` 段落排序生效，`/search` 仅影响文档分，时间专项 case 2 退回基线；未来年护栏使 2027/2030 不重排。
- **未改**：0.8、recency <2020、今年/最新规则、`page_class` 定义、`historical` 优先级；±1 同权、current 偏弱、`2026届`/`19xx` 属 H2c 候选。`/ask` LLM 端到端在无 key 时未核验。
- 产物：`rag/h2/`、`rag/h2b/`、`rag/current/`；口径见 `../期末项目_任务板块.md` §41。

## §100.17 补记：H4/H4.1 端到端与 `/ask` 时间字段（2026-11-24）

- **H4**：6 条 `/ask` 实跑均有终态、HTTP 200；test-007 首条 `2021-09-06`、4 条 5 年 + 1 条 12 年 badge；test-011 单次 64.8 s `degraded/verification_unavailable`，judge 60.67 s，边界未修。
- **H4.1**：`/ask` payload 增加 `time_intent/time_changed/time_reordered/time_meta`；dev-003、case1、case4、case9 为 answered 且时间重排，case6 为 refused 且 `future_query_answered=false`；冷态 test-007 `/search` 分段 `1332.882/448.161/19.959 ms`。
- 产物：`rag/h4/`、`rag/current/server.py`（`d8b27342…`）与 `SHA256SUMS`；未改 scorer/prompt/索引/sidecar。

## §100.18 补记：H5a 时间解析与护栏修复（2026-11-24）

- **解析与护栏**：标题年份加数字边界，排除电话/编号/金额；优先级 explicit > relative > current > historical，`以前/之前` 不再单独触发 historical；补 `2025-2026年度`、`2026届`、`1999年`；explicit 带“最新/目前”同时启用 current；2027 无日期/标题命中时 future guard 保持空 factors，有 title 命中则 in_window。
- **结构修复**：`page_class` 改为 `total>=500 and (count>=2 or total>=800)`；日期年份先做 `[:4].isdigit()`，非法值按无日期处理。
- **回归**：单测 6/6；dev doc17 仍 `14/17`、MRR `0.5294`，all18 `14/18、11/18、0.5`；001/006/008/024 与 F0 的 rank/sha1/score 逐项一致；时间专项 10 条 top1 不变差，case5 改为 explicit 后 top1 分别为 2021/2021，case6 因标题“2026—2027学年”命中 2027 仍不触发 future guard。
- 产物：`rag/h5a/`、`rag/current/server.py`（`4eab0baa…`）与运行副本；未读 test/HTML，未改 ×0.8/current 阈值/排序公式/prompt/judge/索引/JSONL。

## §100.19 补记：H5b 学年区间与边界语义（2026-11-24）

- **区间模型**：查询与标题都识别 `19xx/20xx` 学年区间；≤5 年补中间年，超过只留端点；单点查询只比区间 start，区间查询比 start/end；`2026—2027学年` 规范年为 2026，2027 单点查询触发 `future_guard`。
- **边界与保护**：`2020年以前`→`historical_upper` 只降 `>2020`，`2020年以后/起`→`since` 只降 `<2020`；recency `<2020` 跳过 `intent.years`，所以 `2018年最新修订` 不再误伤 2018 文档。
- **回归**：单测 8/8；dev doc17 `14/17`、MRR `0.5294`；F0 四题逐项一致；case5 top1 `2021→2018`，case6 `future_guard=true/changed=false`，其余 8 条时间专项 top-5 不变。
- 产物：`rag/h5b/`、`rag/current/server.py`（`7e832f8a…`）与运行副本；未读 test/HTML，未改 ×0.8/current 阈值/排序公式/prompt/judge/索引/JSONL。

## §100.20 补记：H5c 区间与多表达边界（2026-11-24）

- **区间**：裸年区间也可展开；`2020-2023年选课`→`[2020..2023]`；区间查询标题只比 start，`2027-2028学年` 不再被 `2026—2027学年` 的 end 命中，future guard 生效。
- **recency/多表达**：guard 扩到 `intent.years ∪ window ∪ title_hits 文档`；`2020年以前和2023年以后` 同时记录 upper/lower；`去年以前`→`historical_upper/2025`；所有分支统一 8 键。
- **年份边界**：标题 20xx 限 2000–2035，19xx 需“年”后缀；编号/金额不命中。
- **回归**：单测 13/13；dev doc17 `14/17`、MRR `0.5294`；F0 四题一致；时间专项 10 条 top-5 与 H5b 完全一致，case5/case6 保持。
- 产物：`rag/h5c/`、`rag/current/server.py`（`8c122b1f…`）与运行副本；未读 test/HTML，未改 ×0.8/current 阈值/排序公式/prompt/judge/索引/JSONL。

## §100.21 补记：H5d 标题匹配与联合边界（2026-11-24）

- **标题匹配**：单点年份与查询 `years` 取交集，区间只认 start；`2020-2023年度` 命中标题“2021年”，`2027年` 不命中“2026—2027学年”。
- **上下界**：多个 upper 取 max、lower 取 min；`2020年以前和2023年以后` 只降 `(2020,2023)` 内文档；`2020年以后最新` 为 `since+recency`。
- **边界收紧**：查询区间要求 `年/学年/年度` 或学期上下文；标题裸年排除金额/名次/编号/届等量词；`今年以前/之前` 归 current。
- **回归**：单测 19/19；dev doc17 `14/17`、MRR `0.5294`；F0 四题一致；时间专项 10 条 top-5 与 H5c 完全一致，case5/case6 保持。
- 产物：`rag/h5d/`、`rag/current/server.py`（`b4e1bf95…`）与运行副本；未读 test/HTML，未改 ×0.8/current 阈值/排序公式/prompt/judge/索引/JSONL。

## §100.22 补记：H5e 区间交集与混用边界（2026-11-24）

- **交集/并集**：`lower<=upper` 取交集，仅降区间外；`upper<lower` 保持并集。`2020年以后至2023年以前` 只降 2019/2024。
- **届别/首年**：标题年份支持“届”，`2026届推免` 命中；`2020年—2023年选课` 展开 `[2020..2023]` 且 `is_range=True`。
- **混用**：since+recency 跳过 `year>=lower`，2019 不再被 `<2020` 降；explicit 不把边界年混入 years，2015 仅作 upper 并叠加到 explicit 窗口过滤。
- **回归**：单测 24/24；dev doc17 `14/17`、MRR `0.5294`；F0 四题一致；时间专项 10 条 top-5 与 H5d 完全一致。
- 产物：`rag/h5e/`、`rag/current/server.py`（`4071f424…`）与运行副本；未读 test/HTML，未改 ×0.8/current 阈值/排序公式/prompt/judge/索引/JSONL。

## §100.23 补记：H5f 边界保护与全链路回归（2026-11-24）

- **边界**：标题命中文档豁免 upper/lower 二次降权；边界与 explicit 窗口无交集时跳过边界过滤，只按点年份重排。
- **单测/回归**：25/25；dev doc17 `14/17`、MRR `0.5294`；F0 四题一致；时间专项 10 条与 H5e 完全一致。
- **端到端**：6 条 `/ask` 均有终态，case6 refused 且 `future_query_answered=false`；无头 Edge 五项前端检查通过，375px 无横向溢出。
- **eval.sh**：无跳过 E2a 的开关，按红线未硬跑；E2a 未重算，未读 `queries_test.jsonl`。
- 产物：`rag/h5f/`、`rag/current/server.py`（`7994d351…`）与运行副本；未改 ×0.8/current 阈值/排序公式/prompt/judge/索引/前端。

## §100.24 补记：H5g 性能与 eval.sh 非 test 分支（2026-11-24）

- **检索同路径**：`retrieve_for_ask` 改走 `fast_query+Q.search`；20 条查询的 `/ask` top-50 与 H5f 逐条一致。
- **性能**：日期四字段改单连接批量 `IN (...)`；新增查询表达式 LRU 2000；20 query × 30 轮 warmup 3，p50 `326.76 ms`、p95 `401.85 ms`、max `486.39 ms`，超 500 ms 为 0。
- **护栏**：visible 早退清零 `downweighted`；正 BM25 用 `/factor`，避免极端词频反转；时间语义与 ×0.8/current 阈值未动。
- **评测**：`g1_eval.py`/`eval.sh` 支持 `--skip-e2a`；非 test 分支 48/48 通过，doc `113/73`、段落 18 条、E1b 全绿，E2a 明示 `test frozen`，未读 `queries_test.jsonl`。
- 产物：`rag/h5g/`、`rag/current/server.py`（`287769e7…`）与运行副本；未改排序公式、prompt/judge/索引/sidecar/前端。

## §100.25 补记：H5h 运行护栏与输出保护（2026-11-24）

- **judge/超时**：`call_llm` 接受实际 `base_url`，judge 走 `JUDGE_BASE or BASE`；单次 30s、重试 1 次，最坏 120s + 检索，前端 150s 留余量。
- **启动/空查询**：`--date` 缺文件 exit 4 并打印路径；纯符号 `/search`、`/ask` 返回 400“查询无有效词项”，不再触发 FTS 503。
- **eval 保护**：`--skip-e2a` 默认写 `rag/g1/eval_out_skip_e2a`；实测 48/48，原 `eval_out` 哈希/mtime 未变。
- **前端**：年份限 2000–2026 且前后非数字；refused 切搜索同步 URL；150s 超时与“最坏约 2 分钟”提示上线。
- **回归**：25/25 + 7/7；dev doc17 `14/17`、MRR `0.5294`；F0 四题一致；时间专项 10/10；三态/badge/375px 全过。
- 产物：`rag/h5h/`、`rag/current/`；server `d72f58fa…`、index `9a34df56…`；未读 test，未改时间语义/排序公式/prompt/judge prompt/索引/sidecar。

## §100.26 补记：H5i judge key、前端 400 与 flash 评估（2026-11-24）

- **judge key**：`call_llm` 增加 `api_key`；`verify_answer` 使用 `RAG_LLM_JUDGE_API_KEY or RAG_LLM_API_KEY`。独立 base 与 key 同时存在才可判 `cross_provider`，缺任一项记 `same_key`；假 key 的 401 走 `degraded/verification_unavailable`，`/ask` 仍 200，`/health` 仍 200，日志无 key/Bearer。
- **前端 400**：`runAsk` 的 catch 先判 `httpStatus===400`，显示“查询无有效词项，请换一种问法”；实际执行内联 JS 的 DOM harness 验证只发 1 次 `/ask?q=___`、没有 `/search`、result cards 为 0。下划线 `___` 与纯标点一样返回 400。
- **flash judge**：使用 `rag/e2/kappa_items.jsonl` + `kappa_labels.json` 的 300 条冻结标签，仅以 `deepseek-flash` 重跑；A `0.0`（v4-pro 无定义）、B `0.540541`（−0.093661）、C `0.753846`（+0.112055）、D `0.418084`（−0.098824）。74 次批量调用均值和 p95 为 `3015.51/9558.42 ms`；单条等效 `737.49/1911.68 ms`。默认 judge 模型仍是 `deepseek-v4-pro`。
- **口径提醒**：C 的 flash 标签是严格三态新判定，输入与盲标工具一致（query/system_status/answer/evidence_summary），不读取 `answerable` 或 `should_refuse`；A 因人工 100/100 support，flash 判出 15 unrelated/3 partial 后 κ=0，不能写成“比 v4 回退”。
- **时间/分词**：`去年报到之前` 归 `historical_upper/2025`，`今年报到之前` 保持 `current`；纯下划线被 `fast_query` 视为空词项。19xx 前端 badge 仍“年份未知”，后端时间重排可用，记为已知展示不对称。
- **回归**：单测 `25/25 + 7/7`；dev doc17 `14/17`、MRR `0.5294`；F0 四题一致；时间专项 10/10。`rag/current/server.py` 与运行副本同为 `6aae8d2e…`，index 同为 `6d8aa1d8…`；未读 `queries_test.jsonl`，未改 ×0.8、current 阈值、排序公式、prompt/judge prompt、索引/sidecar。

## §100.27 补记：H5j 相对年跨词与收工存盘（2026-11-24）

- **相对年 mask**：先对 `TIME_UPPER_RE` 命中区间打空格，再跑 `TIME_RELATIVE_UPPER_RE`；`去年发布的2020年以前规定` 得到 upper `2020`/years `[2020]`，`去年报到之前` 仍为 `2025`。修复没有改 ×0.8、current 阈值或排序公式。
- **run.sh 覆盖**：新增 `PRE_JUDGE_KEY/PRE_JUDGE_BASE/PRE_JUDGE_MODEL`，在 source `.env` 后恢复调用方值；`h5j_env_probe.py` 实际验证 judge 三变量均生效，主模型保护不变。
- **回归**：单测 `27/27`；dev doc17 `14/17`、MRR `0.5294`；F0 四题一致；时间专项 10/10 与 H5i 完全一致；未读 test。
- **收工**：项目与运行区 `__pycache__` 清除；`.tmp/.part/.swp` 为 0；8765/8766/9222–9224 无监听；doc/para/sidecar mtime 分别保持 `2026-11-14 19:47`、`2026-11-20 23:10`、`2026-11-24 13:43`。全部 SHA 清单重算后见 `rag/h5j/h5j_hashes.json`。
- **未闭环**：WSL interop socket 缺失，Windows `taskkill` 不可用；两个 Edge 临时 profile 被进程锁定，未完全删除。WSL 可关，但 Windows 侧 Edge 需人工确认。
- 产物：`rag/h5j/`、`rag/current/`；server `460e6890…`、run.sh `68685869…`、index `6d8aa1d8…`；下次从 `rag/h5j/h5j_report.md` + §52 开始。

## §100.28 补记：H11.1/H11.2 启动预热与静态词表（2026-11-25）

- **H11.1**：增加词表预热（164 词、155 df），冷态 P95 `844.307 ms`（6/10 超 500）、热态 `409.830 ms`（0/10），启动 8.535 s；按约定冷态未过门即停，不再加码。
- **H11.2**：词表改为静态文件 `rag/current/warmup_terms.txt`（164 行去重），`server.py` 不再 import/读取 `queries_dev.jsonl`、`h2_time_cases`、`h7_3_cases`；缺文件时跳过词表预热只跑 3 条固定检索。
- **复测**：冷态 P50/P95/max `470.961/705.806/743.368 ms`（3/10 超 500），热态 `335.756/421.275/444.225 ms`（0/10），启动含预热 `6.487 s`，`RAG_WARMUP=0` `597.703 ms`。
- **回归**：dev doc17 `14/17`、MRR `0.5343`；时间专项 10/10；F0 4/4；日志 key 命中 0；未读 test。
- 产物：`rag/h11_2/`、`rag/current/server.py`（`h11_2-20261125`）与 `warmup_terms.txt`；冷态单条超线记为已知边界，演示前 warm 一轮。

## §100.29 补记：H17 来源链接在线优先与本地存档（2026-11-25）

- **`/page`**：HEAD 2s、跟随重定向、`verify=True`；2xx/3xx 跳原 URL，4xx/5xx/SSL/超时跳 `/archive?sha1=`；按 URL 缓存 600s（LRU 2000）。`search3_venv` 无 `requests`，用 `urllib.request` 等价实现并遵循环境代理。
- **`/archive`**：从 `para` 表按 sha1 取段落，输出标题、原 URL、发布日期、正文；内联 CSS、无外部资源，顶部固定“原站不可用，以下是本地存档”。
- **实测**：dev-001 五条引用中 art 404×2、www1 证书过期×2 落存档（4831/13240 B），cmst 200×1 回原站；三篇存档页均 200 且有正文。`/search` dev-001 top-10 与 F0 逐项一致；`/ask` dev-001 仍 answered、5 条 citations。
- **产物**：`rag/h17/h17_report.md`、`h17_links.json`；server `83282eb9…`、index `e46bc465…`；未改检索/生成/时间/实体/prompt/judge/索引/sidecar，未读 test。

## §100.30 补记：H18 /page 信任边界与无正文回退（2026-11-25）

- **`/page`**：只接受 40 位 sha1，从 doc 表查规范 URL；`url` 参数不参与跳转。仅 `ruc.edu.cn` 及子域发 HEAD 探测，非校内直接 302 `/archive`。`/page?url=https://example.com` 400，未知 sha1 404。
- **`/archive`**：para 无行时回退 doc，200 HTML 显示标题、原 URL、发布日期与“该页原站无可提取正文”；实测 `c3d81c82…`（清史国际）1365 B。
- **HEAD/缓存**：405/501 回退一次 GET（2s，只读状态码）；本地 405→200 判在线、405→404 判离线；在线 TTL 600s、离线 60s。
- **前端/回归**：搜索与降级卡标题走 `/page?sha1=`、右下“本地存档”，问答来源卡保持 `&url=` 兼容；无头 Edge 实测同一 art sha1 同时生成两链接。dev doc17 `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`；VERSION `h17-20261125`，server `0eb9227b…`、index `c4b78368…`。

## §100.31 补记：H19 无回归验证与收工（2026-11-25）

- **§0 验证**：完整 query `answered`/5 citations/3 claims；短 query `answered`/5 citations/8 claims，第 3–5 条为清史研究所页面，确认漂移由输入导致；无正文 `c3d81c82…` 返回 200、1365 B、含提示。
- **直链/文档**：来源卡 `linkTitle` 去掉 `&url=`，与搜索卡统一；MANIFEST 改 H18（server `0eb9227b…`、index `c4b78368…`），H19 index `7162d14a…`；EVIDENCE/README/SUBMIT/数据卡补 H17/H18 与 `51` 份 `463` 条。
- **哈希/回归**：补 h15/h16/h19 清单，清单校验见 `rag/EVIDENCE.md`；h14 同款回归 + demo 在 `0eb9227b` 上全过：dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、h7_3 `29/29`+`6/6`、demo `8/8`。
- **收工**：8765/8766 已停、无监听；`sync` 已执行；三库 mtime 未变；`__pycache__`/`.tmp` 清零；WSL 可关。

## §100.32 补记：H12–H16 哈希口径、入口、版本与报告（2026-11-25）

> 时间顺序位于 §100.28（H11.2）与 §100.29（H17）之间；为保留既有编号，本节补记在后。

- **H12**：清理 `h2/h5c/h5f/h7_3` 的 `__pycache__`；哈希复验改为“有效条目/注释行”口径；清单校验见 `rag/EVIDENCE.md`。
- **H13**：`rag/run.sh` 改为转调 `rag/current/run.sh` 并透传参数；`main()` 增加 `INDEX.exists()` 缺失 exit 3；`h7_3` `29/29`、用例 `6/6`、demo `8/8`、`h13_ask6` `6/6`、纯符号 400 通过。Edge 实机因 WSL interop `UtilBindVsockAnyPort:307 socket failed 1` 未跑，按实留档。server `9fca8b2b…`；清单校验见 `rag/EVIDENCE.md`。
- **H14**：词表口径收口为“学历 3 / 专业 30 / 学院 29”；README 的 MRR 改 `0.5343`；数据卡主表切 H12 终态、H5 基线单列；VERSION 改 `h13-20261125`、server `cd155cb8…`。在 `9fca8b2b` 上同哈希回归全过：dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、h7_3 `29/29`+`6/6`；H14 归档后清单校验见 `rag/EVIDENCE.md`。
- **H15**：README/EVIDENCE/SUBMIT/交接中的写死哈希数字改为引用 `rag/EVIDENCE.md` 唯一口径；数据卡 `/ask` 改指 `h13_ask6.json`；MANIFEST 补 `h14_regress.py`。未新增归档目录。
- **H16**：`rag/g2/报告_期末项目.md` 切到 H14 终态（dev `14/17`、hit_all `11/17`、MRR `0.5343`、时间 `10/10`、实体 `6/6`、压测 P95 `807.6`、热 P95 `421.275`、`/ask` 9/11/0、demo `8/8`）；新增“时间感知检索”“实体消歧”两节，已知限制补 5 条；`rag/g2/SHA256SUMS` 重算通过。
- **产物**：`rag/h12/`、`rag/h13/`、`rag/h14/`、`rag/h15/`、`rag/h16/`；复跑入口分别为各组 `*_report.md` 与 `h14_regress.py`、`h13_h7_3_checks.py`、`h13_demo8.py`、`h13_ask6.py`。

## §100.33 补记：H20 非确定性实验（2026-11-26）

- **采样**：生成与 judge 共用 `call_llm`，请求体 `temperature=0`，无 `top_p`/`seed`；生成 `deepseek-flash`、judge `deepseek-v4-pro`，judge base/key 未独立配置，独立性 `same_key`。
- **重复**：短 query 5/5 answered，claims `8/7/8/8/8`、citations 均 5、unsupported 0；完整 dev-001 5/5 answered、claims 均 3、citations 均 5、unsupported 0。答案文本 5/5 各不相同，但引用集合相同，差异是措辞与 claim 切分。
- **内容**：短 query citations 3–5 为清史页面，但 claims 只引用 [1]/[2] 的 art 简章，未引用清史，未出现“召回漂移导致的有据错答”。
- **判定**：answered `10/10`、unsupported `0/10`；不改温度/seed。产物 `rag/h20/`；复跑 `python3 rag/h20/h20_run.py`。

## §100.34 补记：H21 23:36 unsupported 溯源与工程修正（2026-11-26）

- **时间澄清**：23:36:08 实际是纯符号 `！！！` 的 HTTP 400（`d0_access.jsonl` 第 1389 行），不是 unsupported；23:30–23:40 的真正 unsupported 在第 1372 行（23:33:52 短 query）与第 1382 行（23:35:24 `清史国际`）。
- **判定**：两次 judge 均正常返回，`judge_ms` 为 `16338.283` / `11431.656`，远低于 30s；`judge_error` 字段不存在，reason 为 `unsupported_claim`，所以不是超时/解析失败/degraded，而是 judge 判定 2 个/若干 citation pair 不支持。support 分别为 `0.777778`（7/9）与 `0.5`。
- **证据缺口**：访问日志只存 `ask_status/reason/judge_ms/citation_support_rate`，不存 `verification.claims`；`h17_8765.log` 只有 4 行启动日志。被判不支持的 claim 原文与对应证据无法从现有日志还原；23:38:42 同短 query 复跑 answered、support 1.0，说明是 judge/生成非确定性的一次判定。
- **对照**：23:00–24:00 `/ask` 21 次：answered 11、refused 7（generator_insufficient 5 + unsupported_claim 2）、degraded 1、HTTP 400 2。
- **工程**：MANIFEST 第 41/43 行改 `0eb9227b…`/`7162d14a…`，顶部补 H20/H21，复验表补 h18/h19/h20；run.sh 第 43 行加 `-B`，删 `工具/search3/__pycache__`；起服 `/health` 200、pycache 0，current/SHA 6/6。产物 `rag/h21/`（报告、证据 JSON、SHA256SUMS）。

## §100.35 补记：H22–H25 文档、短语加权、实体树与 list_page（2026-11-26）

- **H22/H23**：G2 §11 补 H17–H21；H23 8766 坏 `base_url` 实测 `degraded/model_unavailable`，短 query 标题短语加权（≤16 字，title `1.6` / body `1.1` / none `0.85`），dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、demo `8/8`。
- **H24**：新增 `entity_tree.json`（15 父单位 / 70 去重节点 / 103 词项）；content_page `exact 1.0 / 同院 0.7 / 其他 0.6 / 无单位 0.9`；短 query `/ask` 目标 2 段 + 清史 2 段；`/search` 目标 rank 1，但 list_page 豁免导致 2–5 名为 list。
- **H25**：list_page 改为减半 `1.0/0.85/0.75/0.95`；短 query `/search` 目标 1、徐悲鸿 5、日语 6、清史 8、企业家 18/19；2–4 名为无单位 content（×0.9 > 同院 ×0.7），且全库仅 1 条“东方女子学堂”简章，故“目标简章 ≥2”未达成，如实记。
- **回归/产物**：dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`；demo `8/8`；产物 `rag/h24/`、`rag/h25/`；server `576f05d4…`、entity_tree `1eec0e77…`、VERSION `h25-20261126`。

## §100.36 补记：H26 短 query top-5 内容核查与条件调参（2026-11-26）

- **内容判断**：H25 top-5 第 2–3 名为清末女子师范教育论文/英译，第 4 名为社会学视野网推荐阅读，均与“东方女子学堂”或“艺术学院招生”无关；第 5 名徐悲鸿“优雅女子学堂”为艺术学院相关。
- **调参**：content `exact 1.0 / 同院 0.75 / 其他 0.6 / 无单位 0.65`；list `1.0 / 0.85 / 0.75 / 0.8`；未改时间 ×0.8、实体冲突 ×0.8、current 阈值、排序公式、prompt/judge/索引/sidecar。
- **结果/边界**：`/search` 目标 `55.67` → 徐悲鸿 `13.50` → 优雅 `13.01` → 日语 `12.59` → 曲江 `12.48`；清史 7、企业家 9/10；日语第 4 未达“≥5 名之后”，差 `0.11`，未再调系数。`/ask` 目标 2 段、清史 3–4、徐悲鸿 5。
- **回归/产物**：dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、demo `8/8`（首轮 test-010 judge 超时 degraded，复跑通过）；`rag/h26/`；server `13b09584…`、VERSION `h26-20261126`。

## §100.37 补记：H27 AND/OR 显式解析只读实验（2026-11-26）

- **方法**：独立脚本 `rag/h27/h27_logic.py`，以 `server.fast_query` 为现状基线；同一 BM25、`body_len>=50`、top-10 下比较现状、显式 AND、显式 OR；OR 分支把“的/类专业/申请”等共享后缀分发到各分支。
- **数字**：8 条中 4 条 AND 与现状完全同 hits/top10；口译 `72/138/380`、博士 `1328/1505/2622`、奖学金 `376/376/5608`、金融 `7260/7260/12159`；30 条抽样 28/30 有中心词重叠，2 条跑偏。
- **结论**：显式 AND 无稳定收益；显式 OR 只扩召回，top-5 精度未同步（口译 top-1 变会议新闻、2023/2024 top-1 变列表页、奖学金 OR 混入经济学院）；不建议直接上线，若后续做只解析 OR 连接词并保留现有排序/门槛。
- **产物**：`rag/h27/{h27_report.md,h27_logic_compare.json,h27_sample30.json,SHA256SUMS}`；复跑 `~/search3_venv/bin/python -B rag/h27/h27_logic.py`；未改 server/索引/sidecar/prompt/judge，未读 test/HTML。

## §100.38 补记：H28 judge 耗时结构与可优化点（2026-11-26）

- **结构**：judge 在 `verify_answer` 中把所有 claim-citation pair 一次性送入 `call_llm`；`LLM_TIMEOUT=30`、重试 1 次，最坏 60s；`Server(ThreadingHTTPServer)`、`daemon_threads=True`，judge 调用无共享锁/共享连接。
- **实测**：dev-018 8 claims、10 pairs、claim 字符 `[62,23,35,40,57,52,35,30]`、judge 输入 4,232 字，本次 9.99s；test-010 9 claims、9 pairs、`[66,24,56,26,71,55,24,12,35]`、17,508 字（同一 1,836 字证据重复 9 次），本次 27.69s。
- **分布**：220 条 judge_ms p50 `3.09s`、p95 `22.81s`、max `60.67s`；>20s `14/220`、>30s `6/220`、≥60s `3/220`；test-010 历史 max `60.53s` 且 1 次 degraded。结论是证据体积/供应商尾部主导，不是 claim 数。
- **方案/产物**：推荐①并行 3 路并按 evidence 分组，同时取消第二次重试以封顶 30s；②20s 不重试会在历史 6.36% 样本上升级为 degraded；③前 3 claim 仍 1 次请求、覆盖降至 3/8 与 3/9。产物 `rag/h28/`；复跑先起服，再 `h28_capture.py`、`h28_profile.py`。

## §100.39 补记：H29 多 root 豁免与 judge 去重试（2026-11-26）

- **多 root**：新增 `multi_root` 诊断；命中 ≥2 个 root 时 `entity_tree_doc_info` 跳过树降权，factors 实际全 1.0。`艺术学院和新闻学院的招生` roots=`新闻学院/艺术学院`，top-5/top-50 factor 全 1.0；`金融和法律的就业` 通过最小 query-side 金融/法律→财政金融/法学院提示得到双 root，文档侧未新增节点。
- **单 root**：`东方女子学堂招生简章` root=艺术学院，top-5 factor `[1.0,0.75,0.75,0.75,0.75]`，top-5 与 H26 一致；说明豁免只关闭多 root，不改变单 root 系数。
- **judge**：`call_llm` 删除第二次重试，单次 30s；test-010 实测 `30303.627 ms`、degraded，claims 8；首轮 demo 因此 `7/8`（状态差异 1），复跑 test-010 `13344.071 ms`、demo `8/8`、差异 0。代价是 H28 统计的 `2.73%` >30s 尾部直接降级，收益是上限从约 60s 降到约 30.3s。
- **回归/产物**：dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`；`rag/h29/`；server `h29-20261126`、`6bd97562…`；双份同步，8765/8766 已关闭。

## §100.40 补记：H30 生成 1 次重试、judge 不重试（2026-11-26）

- **重试拆分**：`call_llm` 增加 `retries` 参数；生成 `/ask` 传 1 次重试，judge `verify_answer` 传 0 次。每次 attempt 记 `http_status/elapsed_ms/error`，内部 `call_llm_with_attempts` 返回三元，默认二元返回保留以兼容旧脚本。
- **验证**：本地 mock 首次 500、第二次 200，`status=[500,200]`；judge always-500 只发 1 次。test-010 为 answered、8 claims、generation `5.9389s`/1 attempt、judge `10.4841s`/1 attempt；本轮未复现 30s degraded，失败原样记录。
- **回归/产物**：dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`；demo `8/8`；`rag/h30/`；VERSION `h30-20261126`、server `07630809…`；清单校验见 `rag/EVIDENCE.md`。

## §100.41 补记：H31 归档对齐与输入鲁棒性（2026-11-26）

- **归档**：h30 报告第 5/7 行改为 retry JSON 的 `13.139/0.754 ms`、`9 claims/5.939 s/10.484 s`；h30/h26 demo 标题与 `-B` 复现命令修正；删除 0 B 的 `h30_8765.log`。
- **鲁棒性**：20 条输入在 `/search` 与 `/ask` 各 `15×200 + 5×400`；400 仅 `!!!`、`???`、`___`、`——`、`……`；无 5xx/崩溃；空格/全角/引号组 `used` 非空。
- **回归/产物**：dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`；demo `8/8`；`rag/h31/`；清单校验见 `rag/EVIDENCE.md`。

## §100.42 补记：H32 尾差与 50 条分层相关性抽样（2026-11-26）

- **尾差**：h31 demo 标题改 H31、复现命令改 `-B rag/h31/h31_demo.py`；G2 §11 标题扩为 H17–H31，并补 `15×200 + 5×400`、3 条 degraded 为 judge 30 s 上限、`589/589`。
- **抽样**：固定种子 `20261127`，五类各 10 条（招生报名/课程培养/时间通知/超语料/复合长句）；来源混合 dev、时间专项、实体用例、manifest 标题与构造负例。
- **结果**：`/search` 50/50 HTTP 200 且各返回 5 条；top-1 overlap `32 yes / 9 partial / 9 no`；异常 `9` 条（门限 15）；超语料拒答 `10/10 = 100%`；复合长句 top-1 `8 yes / 1 partial / 1 no`；top-5 中 no-overlap 文档 `57` 条。
- **产物**：`rag/h32/{h32_report.md,h32_sample50.json,h32_sample50.py,h32_anomalies.md,SHA256SUMS}`；异常 qid 为 `H32-008/015/021/031/033/035/038/039/048`；复跑先起 8765，再 `~/search3_venv/bin/python -B rag/h32/h32_sample50.py`。
- **边界**：未改检索/排序/prompt/judge/索引/sidecar；未读 test/HTML；清单校验见 `rag/EVIDENCE.md`。

## §100.43 补记：H33 list_page 时间降权与空标题过滤（2026-11-26）

- **时间规则**：`TIME_LIST_FACTOR=0.9` 只作用于 list_page，content_page 仍 `0.8`；仅 explicit 或 recency=true、有效日期 `<2020` 生效，精确年份、无日期、suspect_future 不罚。
- **展示规则**：`/search` 与 `/ask` 的空/纯空白标题稳定后置并标“无标题”，重新编号但不删证据；不足 5 条时按原顺序补足。
- **边界结果**：H32-021 top-1 由“课程资源_历史学院”2012 list_page 变为 2024 选课通知；H32-035 的空标题落到第 5 条“无标题”，无空字符串卡片。
- **回归/边界**：dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间 10/10 产出，case 2/4/7 为预期 list_page 变化；F0 `4/4`；demo `8/8`、状态差异 0；H32-008 的 page_class 误判与 H32-048 的单中心词漂移只记录。
- **产物/哈希**：`rag/h33/`；server `eac7263b…` 双份一致；清单校验见 `rag/EVIDENCE.md`；未改实体树系数、时间 `0.8`、current `<2020`、排序公式、prompt/judge/索引/sidecar。

## §100.44 补记：H34 page_class 平均段长与诊断清零（2026-11-26）

- **判据**：多段页在 `count>=2 && total>=500` 后按 `avg_len=total/count` 判定，`<80` 为 `list_page`，`>=80` 为 `content_page`；单段页仍按 `total>=800`。
- **诊断**：`time_doc_info` 的 `not_in_window` 与 `not_has_recent` 早退分支均清零 `downweighted/list_downweighted/changed`，不再出现 `changed=false` 而 `list_downweighted>0`。
- **结果**：H32-008 首位仍是“教育公告 - 人才培养”，实测 `5` 段、`856` 字、均值 `171.2`，按 `<80` 仍判 `content_page`，验收失败原样保留；H32-021 与 H32-035 保持改善。
- **回归/版本**：dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间专项 `10/10` 产出；F0 `4/4`；demo `8/8`、状态差异 0；VERSION `h34-20261126`，server `126a1f57…`（H34 历史沿革）双份一致。
- **产物/边界**：`rag/h34/`；未改实体树系数、时间 `0.8/0.9`、current `<2020`、排序公式、prompt/judge/索引/sidecar；清单校验见 `rag/EVIDENCE.md`。

## §100.45 补记：H35–H39 清单封板、生成归因与停手（2026-11-27）

- **清单封板（H35/H36）**：H34 的 10 个产物补齐；H36 将交付清单统一到 `72/638`（runtime 另列 `2/6`），并设 h36 为最后封板目录；此后不再新增阶段目录与清单。
- **生成归因（H37/H38-A）**：H37 初判 13 条 partial/low 均为生成缺口；H38-A 复核 8 条后改判：query 级生成 `4/8=50.0%`、切片 `1/8`、检索 `1/8`、噪声 `2/8`；点级生成 `6/11=54.55%`，H37 的“100% 生成缺口”不成立。
- **prompt 负结果（H38-B）**：同 query、同 citations 的 v1/v3 离线 A/B 未过门；judge 覆盖 `25/45→23/45`，6 个真实缺口点改善 `0/6`，不上在线全量。
- **分号修复（H38-C1/C3）**：`split_claims` 只按句号/问号/感叹号/换行断句，不把分号当句界；11→9 条切分零丢失。历史沿革 VERSION `h38c-20261127`、server `b048f3fb…`，dev answered `16/18`、support `1.0`。
- **停手（H39）**：删除 `rag/e1/__pycache__`，全仓缓存/临时文件清零；写 `rag/answer/STOP.md`，停止语义层迭代，后续只允许 cross-encoder、语料补齐、标准停用词表三项换机制实验。

## §100.46 补记：H41 镜像去重与 H42 代码小修（2026-11-28）

- **H41 去重**：`retrieve_for_ask` 选 top-5 前按不同 sha1 的 simhash + Jaccard 0.8 跳过镜像，不足 5 条从 top-50 顺延；dev 同文重复对 `18→0`，answered `16/18`，support `49/49=1.0`，answered 引用均为 5 条；时间 `10/10`、F0 `4/4`、demo `8/8`。
- **H42 S1**：补足循环遇 top-50 外候选由 `break` 改 `continue`，不越过 top-50、不提前退出；VERSION `h41-20261128`，最终 server `3d436cd1…`、静态页 `31ece41c…`。
- **哈希沿革**：H38-C3 `b048f3fb…` → H41 `3f8de0a3…` → H42 S1 `3d436cd1…`；证据见 `rag/answer/h41_dedupe.json`、`rag/answer/h41_report.md`、`rag/answer/h42_report.md`。
- **H43/H44 同哈希补证**：H43 在 `3d436cd1…` 上重跑，support `57/57=1.0`、demo `8/8`、去重 `18→0`；H44 解绑 g1 顶层文档绑定，g1 自身 `10/10`。

## §100.47 补记：H43–H46 同哈希证据、注释与文档收口（2026-11-28）

- **H43/H44**：`3d436cd1…` 上重跑去重与 demo，support `57/57=1.0`、demo `8/8`、同文重复对 `18→0`；g1 清单解绑三份顶层文档后自身 `10/10`。
- **H45/H46**：H45 完成三处注释与 8765/8766 核验；H46 分两批为 14 个核心函数补 docstring/单行注释，去注释后 token 与改前一致，未改逻辑、常量、正则或顺序。
- **产物**：`rag/answer/h45_report.md`、`h46_report.md`、`h46_diff_proof.json`；current 清单 `7/7`。

## §100.48 补记：H47–H49 实体树放宽、来源卡分区与同文档标注（2026-11-28）

- **H47**：只读模拟显示解除 16 字限制后 dev gold 误降 `0`、时间 top-1 变化 `0`；H47-B3 将 `/ask` 实体树上限放宽至 `60` 字，dev-001 第 5 条仍为新闻学院，因子已乘入。
- **H48/H49**：答案引用卡按 citation 正常展示、未引用证据折叠；同一文档多段时从第二次出现起标“同一文档另一段”；仅改前端，`/ask` 与 `/search` 响应结构不变。
- **验收**：dev-001 的 `[1][2]` 正常、3–5 折叠；`[2][4]` 标注同文档；拒答态列表不变；index `f2e1246d…`。

## §100.49 补记：H50–H51 最终验收与短语互斥（2026-11-28）

- **H50**：最终哈希 `c09308d1…` + `f2e1246d…` 的 13 项总表中，dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`、F0 `4/4`、demo `8/8`；实体 `5/6` 与 answered `15/18` 两项低于基线，保留原值。
- **H51**：实体 major/degree 冲突文档的 phrase factor 封顶 `1.0`；h7_3 离线链路补 phrase/tree；judge `45s`、`retries=0`，生成 `1` 次重试；实体 `6/6`、dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、answered `16/18`、support `1.0`、judge P95 `23283.669 ms`。
- **版本/产物**：server `bf2bc36b…`、VERSION `h51-20261128`；H52 前端 `/ask` 超时改 `115s`，`h7_3_cases.py` 默认输出 `rag/answer/h51_entity6.json`；证据见 `rag/answer/h51_report.md`、`h51_demo/`。

## §100.50 补记：H54–H55 OR 提示与 semantics（2026-11-28）

- **H54**：前端补 OR 退化提示、无日期不猜年份、拒答 query 记忆；仅改 `static/index.html`，index `1faf72a2…`。
- **H55**：`handle_search` payload 仅追加 `semantics` 字段，H55 当时 server `2bd06cda…`；OR 查询 `我的课表哪里查` 实测首行提示可见，AND 查询 `中国人民大学` 无提示。
- **回归/收口**：dev `14/17`、hit_all `11/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、demo `8/8`；8765/8766 已停，current `7/7`；证据见 `rag/answer/h55_report.md`、`h55_or_check.json`。

## §100.51 补记：H58–H61 邻段扩展、同文去重与最终验收（2026-11-28）

- **H58**：`/ask` 选中段落后并入同 sha1 的 k+1 段（合并 ≤800 字，仍 5 条 citation）；dev-004 `refused→answered`、claims 4、support 4/4、term `1/3`；dev-011 claims 6、support 6/6。
- **H59**：`/search` 输出前按 simhash 相同 + 正文 Jaccard `≥0.95` 去完全同文；H57-03 grs/gs 单条、50 候选移除 6、输出仍 10；dev `14/17`、MRR `0.5343`、F0 `4/4`；时间 case1 的 `dd8ce907…` 镜像去重后顺延。
- **H60**：`rag/demo.md` 第 7 条 dev-004 预期改为 answered；G2 同步为“邻段扩展后作答，覆盖 1/3 要点”。
- **H61**：server `efdfbb58…`、index `1faf72a2…`；dev `14/17`、hit_all `11/17`、MRR `0.5343`、answered `16/18`；时间 `10/10`、F0 `4/4`、demo `8/8` 差异 0、实体 `6/6`；批次 support `52/54`，同哈希复跑 dev-010 `2/2`、dev-017 `11/11`（归一 support 1.0（62–63 claims，随生成波动））；50 条异常 8、OOC 9/10（H32-039 有据），20 条鲁棒 200×30/400×10、5xx 0。
- **产物**：`rag/answer/h61_report.md`、`h61_final.json`、`h61_dev24.json`、`h61_demo/demo_final.json`。

## §100.52 补记：H62–H63 全量因子、邻段 500 与脚本环境（2026-11-29）

- **H62**：三处 `visible` 早退删除，top-50 全量因子后 dedupe/补位；邻段上限 `500`；纯实体扫描缓存后 p95 `287.74 ms`；server `3d4a4461…`、answered `17/18`、support 1.0（62–63 claims，随生成波动）、demo `8/8`。
- **H63**：`h62_dev.py` 在 source 后的同一 shell 中复跑，`judge_covered=22/51`；demo 预热改真实 query（`case[5]`），标题与复现命令改 H62；h61 覆写声明、调试件清理、current `7/7`。
- **产物**：`rag/answer/h62_report.md`、`h62_dev.json`、`h62_demo/demo_final.json`、`rag/answer/h63_report.md`。

## §100.53 补记：H64–H65 文档口径与阶段一收口（2026-11-29）

- **H64**：全仓哈希口径改 `635`（保留历史说明），`support` 改波动区间 `1.0（62–63 claims）`，不再写死分子。
- **H65**：EVIDENCE 改为 `rag/` 73 份 635 条 + `search3/提交_20261124` 1 份 5 条 = 74 份 640 条（含 2 条注释）；`h63_report.md` 补 demo JSON 的哈希追溯。
- **阶段一收口**：A–G + H0–H65 冻结，server `3d4a4461…`、index `1faf72a2…`、current `7/7`；dev `14/17`、MRR `0.5343`、answered `17/18`、support 1.0、时间 `10/10`、F0 `4/4`、demo `8/8`、实体 `6/6`。
- **判断依据（已纠偏）**：H38-A 的 8 条只覆盖已答答案内部的要点漏写（点级生成 `54.55%`、切片 `9.09%`、检索 `9.09%`、噪声 `27.27%`），**不含 refused 与段落未进 top-5 的排序损失**；`hit_any 14/17`、`hit_all 11/17`、MRR `0.5343`、段落层 `11/14`（MRR `0.6488`）说明排序仍有空间。
- **语料口径**：`52,774` 为 C 类、爬虫范围外、不在索引；`9,563` 为 `body_len<50`、被 `/search` 的 `body_len>=50` 过滤；`590` 为抽取空正文；PDF/附件未解析单列。
- **第二阶段路线**：扩评测集 ≥100（前置）→ 归因（dev 段落 miss、test 误拒只读）→ PDF/附件直链与 200 页抽样 → 停用词表 → 锚文本/子页 → cross-encoder（最后）。
- **产物**：`rag/answer/h64_report.md`、`h65_report.md`、`rag/EVIDENCE.md`、`项目文档/第二阶段_优化路线_20261129.md`、`项目文档/第二阶段_起步提示.md`。

## §100.54 补记：I0–I3 检索侧收口（2026-11-29）

<a id="s10054"></a>

- **I0**：`p2_evalset.jsonl` 100 条冻结（80 可答 + 20 超语料，五类各 20），SHA `a759ec2d…`；三层基线 `/search` R@10 `72/80`、离线段落 any/all `61/58`、`/ask` answered `67/80`，与阶段一 `14/17` 分开报，不混比。
- **I1**：S1 122 词合入 Q（`850f5b4e…`）；dev `14/17`、`11/17`、MRR `0.544118`；p2 answered `67→72`、over `13→7`、R@10 `72→74`、support `0.994286`、citation `53/80`、`/search` p95 `287.74→255.75 ms`；dev `/ask` 复验 `17/18`、support `55/55=1.0`、degraded `0`。
- **I2**：CPU-only 算力边界与检索可兑现上限共同否掉本地神经精排；`T1∩T0=14/17` 只是 top-50 段落命中，不是可引用；T0 `17/14/1`、T2 `6/17`、T3 oracle `3/17`；不实施。
- **I3**：基线可引用 `53/80`；全部可实施反事实净增 `≤+1`（最多 `54/80`），未过 `≥3` 门；C3 依赖单域、控制组净 `0`。
- **冻结**：server `3d4a4461…` / Q `850f5b4e…` / index `1faf72a2…`；检索侧无低成本杠杆。入口 `交接_I阶段_入口.md`，证据 `rag/EVIDENCE.md` 与 `rag/answer/i_stage_summary.md`。

## §100.55 补记：I4–I6 交付/负结果与答辩收口（2026-11-29）

<a id="s10055"></a>

- **口径分列**：阶段一为 server `3d4a4461…` + Q `fd9e535f…`，dev `14/17`、`11/17`、MRR `0.5343` 属离线段落重排 top-5（cap=2），不是 `/search` 文档级或 `/ask` citation；I1 后为 server `3d4a4461…` + Q `850f5b4e…`，dev MRR `0.544118`，p2 answered `72/80`、support `0.994286`、`/search` p95 `255.75 ms`。两套数字只作分列对照。
- **I4 交付层（副本）**：I4.1 附件端点 5 命中/5 空/0 异常，冷 p95 `8.741 ms`、热 `1.277 ms`；I4.2 句级高亮 3/3 命中数字或专名（3-gram ≥`0.35`）；I4.3 两段式首屏 3/3 ≤1 s（`154.998–445.227 ms`）；I4.4 附件卡 3/3 有附件、3/3 无附件无块、同 sha1 仅 1 次请求；I4.5 从零起服 `4885 ms`、3/3 query 200、附件非空。
- **演示边界**：现场 UI 使用独立副本 `rag/answer/i4_ui/run_demo.sh`（8767）；检索/生成核心与 `rag/current` 一致，只新增附件直链、句级高亮、两段式真实进度。`rag/current` 与三元组未动，副本不是交付基线。
- **I5/I6 负结果**：I5.1 邻段截断影子 23 条，answered `22/23`、support `1.0` 两侧不变，49 个截断尾仅消除 42 个，不合并；I6.1 稀有词覆盖四档均破门，最优仍 point `86/109`、dev MRR `0.534314`；I6.2 AND 补池 27/118 前排翻转，但 L0 R@10 `74→71`、dev any `14→13`，不合并。
- **无引用约束对照**：p2 100 条、同 5 条证据；A→B answered `72→76`、over `7→4`、degraded `1→0`；term all80 `64/109→72/109`、judge all80 `70/109→82/109`、平均答案 `81.583→97.671` 字；B 超语料拒答 `19/20`、under_refusal `1`（p2-085）。A 为 citation 级 support `174/175`，B 为 claim 对 5 证据合并判定 `107/107`，分母不同，不直接相减。
- **E2a 误拒归因**：只读 2026-11-21 冻结 server `9fb32d8c…` 存档；六条均 `generator_insufficient`，其中文档未召回 `3/6`（test-005/006/018）、gold 已在 top-5 的段落/生成器不足 `3/6`（test-004/013/016）；未读 test 原题、未重跑。
- **跨厂商裁判**：独立 judge base/key 未配置，状态 `skipped_no_second_provider_key`；未调用第二厂商、未改配置、未重算 κ。
- **产物**：`rag/answer/i4_1_attachments.json`、`i4_2_highlight.json`、`i4_3_progress.json`、`i4_4_ui_check.json`、`i4_5_demo_check.json`、`i5_1_shadow.json`、`i6_1_rare.json`、`i6_2_and_pool.json`、`ablation_no_citation.json`、`test_overrefusal_audit.json`、`kappa_cross_provider.json`、`i4_i6_summary.md`；入口 `交接_I阶段_入口.md`，索引 `rag/EVIDENCE.md`。

## §100.56 补记：跨厂商复验、封板交付与第 16 周展示收口（2026-12-12 至 2026-12-19）

<a id="s10056"></a>

- **跨厂商多模型 900 次校准复验（2026-12-12，取代 §100.55 跳过态）**：对 300 条人工盲标（A=100 / B=102 / C=48 / D=50，其中 D 组人工真负例 n=47）由三家非 DeepSeek 外厂（`claude-sonnet-5-5`、`gpt-6.3-astra`、`gemini-4-hydrogen`）各评 300 条共 900 次（`max_tokens=1024`，覆盖 `99.0%–100.0%`，三厂多数投票 `300/300`）。D 组错配真假阳性三家为 `6.5%–12.8%`（多数投票 `10.6%`），与 DeepSeek 基线 `12.8%` 同量级，说明边界模糊属任务级而非单一厂商偏见；A 组自然引用外厂支持 `68.7%–83.0%`（拒绝 `17.0%–31.3%`），提示同源 `99.43%`（174/175）仅限同源裁判口径，不可作为无偏金标。产物：`rag/answer/kappa_cross_models.json`、`kappa_cross_models_report.md`，已同步写入 `rag/g2/报告_期末项目.md` 与 `rag/answer/报告_I阶段补章.md`。
- **第 16 周可复现封板与 Carbon 终审（2026-12-14 至 2026-12-16，`ee6603a` → `af07bc2`）**：归档 `rag/answer/p2_runtime/c0_build.py`（`a310f145…`），两处 `server.py` 改为便携路径推导 + 6 项启动预检 + 无 LLM key 离线可启动；主报告与 `h6/report_data_card.md` 统一 `date_sidecar_v2` 选中口径（valid `304,073 / 55.83%`、high `290,096 / 53.27%`、none `240,532 / 44.17%`、suspect_future `10`）；5 页展示 PPT 按 DANN 简洁学术风格重构并通过 OOXML 与渲染自检。
- **独立演示副本 `i4_ui` 升级与全栈审计修复（2026-12-19，`7781f23` → `5edbcea`）**：`rag/answer/i4_ui/static/index.html`（`33b443a7…`）升级为宣纸/暗夜双主题、内嵌 5 组 14 条去重演示样例、SVG 证据连线、搜索 7:3 透视侧栏、同题重复页折叠、红点自愈及 `CORPUS_CUTOFF='2026年10月23日'` 跨期口径；`i4_ui/server.py`（`7a83ba0a…`）完成 `and_hits` 透传、附件编码/脱敏、`/page` SSRF 白名单、结构性引语豁免与 `/search` 专用带 `penalized_shas` 豁免的 M3b 标题覆盖提权（`/ask` 与 `rag/current` 零改动）。`v.ruc.edu.cn` 实测 299 页中 295 页为登录壳，决定不补爬；演示环境经 `~/.config/rag_llm_demo.env` 热切跨厂商裁判 `gpt-6.3-astra`（仅运行态展示，不改离线封板口径）。
- **展示终稿与双边交付封板（2026-12-19，`8341a90` → `17d671e` → `413d448`）**：第 3 页内嵌 29.70 秒无声 H.264 录屏（`ppt/media/media1.mp4` 6.85 MiB，裁除浏览器顶栏），`期末展示_增强校园搜索引擎_5页.pptx` 实测 `7.75 MiB`（`0664ad57…`）；`讲稿_3分钟.md` 锁稿 513 实测音节（舞台 2:39–2:49）并同步用户精简排版版（`1065e5d2…`）；`提问备答_1分钟.md`（`f897e970…`）Q6 补记静态快照与在线原页漂移及外链跳转限制。全仓 `rag/` 74 份 `SHA256SUMS` 642/642 PASS，交付目录 `E:/大学学习/大三/大三第一学期/week16_code/` 已双边逐字节对齐；详见 `../期末项目_任务板块.md` §86–§91、`交接_I阶段_入口.md` 与 `rag/SUBMIT.md`。

## §100.57 补记：课程最终报告、作业 3 官方评测与全课程结项（2026-12-25 至 2026-12-29）

<a id="s10057"></a>

- **期末展示收尾**：第 16 周单人展示按终版 6 页 PPT（`期末展示/增强校园搜索引擎_演示文稿.pptx`）与现场版合订稿（`期末展示/讲稿与提问备答_现场版.md`）完成。
- **作业 3 官方评测（157 题 Pooled Top-5）**：课程 BM25 基线 NDCG@5 `0.5068` / MAP@5 `0.7604`；`run1`（纯 BM25，AND 阈值 10）`0.4937` / `0.7875`；`run2`（BM25 + PageRank `α=0.2`，AND 阈值 30）`0.4973` / `0.7922`。
- **最终提交目录与排版收口（2026-12-29，已全部提交）**：`期末提交/` 收敛为双文件夹结构，两份 `.md` 全部图片内联为 base64 Data URI（无独立 `figures/` 目录）；PDF 去除全部装饰性长实线，改用板块间空行与自然段首空两格（`2em`），并补齐 9 张配图（大作业 6 张、搜索引擎 3 张）。
  - `期末提交/大作业/`：仅含大作业报告 `.md` 与 9 页最终 `.pdf`（2,674,203 B），按助教仅看 PDF 口径移除内部文件名与复现命令，完成方式写为“全程单人完成，使用了 Gemini 和 DeepSeek 进行复杂任务辅助”。
  - `期末提交/搜索引擎/`：含搜索引擎技术报告 `.md` 与 5 页最终 `.pdf`（718,840 B），§5.1 按提交包特化对齐；`代码/` 仅保留 12 个搜索引擎核心 `.py` 脚本与 `README.md`（不含作业 1 爬虫源码与 GB 级索引/语料）。
- **结项与脱敏同步**：冻结基线与 74 份 `SHA256SUMS` 全程未改动；公开仓库通过独立脱敏脚本同步至 `IsukaShinji/2026-fall-information-retrieval`（详见 `../期末项目_任务板块.md` §92）。
