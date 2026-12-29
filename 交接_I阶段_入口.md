# I阶段交接入口（2026-12-14 整理，封板修复）

> 阶段二统一记为 **I 阶段**。本文件是唯一入口；根目录不再保留日期版交接。三份旧交接 `交接_第二阶段_20261129.md`、`交接_新对话入口_20261129.md`、`交接_项目收口_20261125.md` 已归档至 `项目文档/交接归档/`，首行均标“已废弃，见 交接_I阶段_入口.md”，仅作历史留档。
> **I0 只读基线先于归因/补料/停用词**；I0 完成并确认前，不改检索、排序、切块、prompt、阈值或 `rag/current/`。

## 1. 先读顺序

1. 本文件。
2. `项目文档/第二阶段_优化路线_20261129.md`（步骤、硬门、回退、五条纠偏）。
3. `rag/answer/STOP.md`（停手标准与已证负结果）。
4. `rag/EVIDENCE.md`（数字 → 文件 → 复跑命令）。
5. `rag/answer/p2_freeze.md`、`rag/answer/p2_evalset_construction.md`、`rag/answer/i0_baseline_report.md`。

## 2. 冻结基线与评测集

- 阶段一（A–G + H0–H65）冻结：server 逻辑 `3d4a4461…`（VERSION `h51-20261128`）、index/static `1faf72a2…`；`rag/current/SHA256SUMS` 7/7；8765/8766 已停。2026-12-14 仅工程可移植性/离线启动修复后，当前交付文件 `rag/current/server.py` 为 `3b6625f4…`，检索/评测逻辑仍等价 `3d4a4461…`。
- I0 评测集：`rag/answer/p2_evalset.jsonl`，100 条 = 80 可答 + 20 应拒答，五类各 20（招生报名 / 课程培养 / 时间通知 / 超语料 / 复合长句）；SHA256 `a759ec2d337abde063f861a79b1a625d6b76e541c67b49a19b214c18b613a83c`。
- 计数口径：`gold_para_ids` 80 条累加 86 条次；跨题去重 75 个独立 `para_id`、68 个独立 `gold_sha1`，其中 12 个 sha1 各被 2 条 query 复用；24 题 / 18 个 URL 与 dev 同页不同事实。
- 阶段一 `doc17 14/17`、`hit_all 11/17`、`MRR 0.5343` 与 `c1_hit14 11/14`、`0.6488` 均来自离线段落重排 top-5（cap=2），不是 `/search` 文档级，也不是 `/ask` citation；三层禁止混比。

## 3. I0 三层基线（只读，已完成）

- `/search` 文档级（80 可答，top=50）：`doc_recall@10 72/80`、`doc_MRR@10 0.640744`、`doc_recall@50 79/80`；20 条超语料全部 HTTP 200、非 5xx、无崩溃。
- 离线段落重排 top-5（80 可答）：all80 `hit_any@5 61/80`、`hit_all@5 58/80`、`MRR@5 0.538125`、`point_recall@5 83/109`；doc_hit（79 条）对应 `61/79`、`58/79`、`0.544937`、`83/107`。
- `/ask` 首轮端到端（80 可答）：answered `67/80`、over-refusal `13`、degraded `0`、citation exact gold hit `51/80`；support micro `151/154=0.980519`、macro `0.990050`；term/judge all80 `56/109=0.5138`、`64/109=0.5872`；dedupe_removed `77`、adjacent_expanded `280`；took p95 `13719.842 ms`、judge p95 `9387.446 ms`。
- 超语料（20 条）：refusal_accuracy `20/20=1.0`、under_refusal `0`、degraded `0`；首轮无重试，`retry_recovered` 全为空。
- 五类明细与 7 类失败标注见 `rag/answer/i0_baseline_report.md` 与 `rag/answer/i0_baseline.json` 的 `aggregates.by_stratum`。

## 4. 产物与复跑

- `rag/answer/i0_baseline.py`：只读采集脚本；不修改 `rag/current/`。
- `rag/answer/i0_baseline.json`：100 条 `per_query` 原始记录、三层聚合、失败标签、meta（server/index/evalset 哈希、起止时间、端口、模型）。
- `rag/answer/i0_baseline_report.md`：≤15 行分层报告。
- 复跑：

```bash
cd "/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论"
set -a; . ~/.config/rag_llm.env; set +a
bash rag/run.sh --port 8765
~/search3_venv/bin/python -B rag/answer/i0_baseline.py
```

## 5. I1 合入结果（已收口，2026-11-29）

- 冻结三元组：server `3d4a4461…`（VERSION `h51-20261128`）/ Q `850f5b4e…` / index/static `1faf72a2…`；`p2_evalset` `a759ec2d…` 不变。
- 合入：仅 `工具/search3/query_full_index_v2.py` 的 `DOMAIN_STOP` 一行改为 S1 122 词；阶段一基线归档 `rag/answer/i1_q_baseline_fd9e535f.py`（复制时 `fd9e535f…`，首行加只读注释后 `3d50c25b…`）。
- I1 成绩：dev `14/17、11/17、MRR 0.544118`；L3 answered `72/80`、over `7`、首轮 degraded `1`（p2-037 生成 `parse_error`，首轮自动回退中间态见 `i1_phaseb_report.md`；按预置判据连跑 3/3 answered 后最终裁决保留 S1，见 `i1_merge_report.md`）、support `0.994286`、citation `53/80`、judge p95 `10550 ms`；50 抽样总异常 `7`（非超语料 `2`）；`/search` p95 `255.75 ms`（n=600）。
- I1 合入后 dev `/ask` 复验（Q `850f5b4e…`，18 条可答，首轮一次）：answered `17/18`、over-refusal `1`、degraded `0`、support micro `55/55=1.0`；唯一拒答 `dev-013`（`generator_insufficient`）。与阶段一数值相同，但本次是 I1 实测，不沿用阶段一结果；原始记录见 `rag/answer/i_dev_ask.json`。
- p2-037 引用第 4/5 位：I0 `3452622/878839` → I1 `3452621/1439288`；差异如实记，不写“引用完全一致”。
- degraded 口径：首轮 degraded 一律如实计；仅当 `reason∈{parse_error, 尾部超时}`、`retry_recovered=true` 且同 qid 复跑出现 answered 时，记“附解释通过”；同一 qid 同哈希连续 2 次 degraded 判系统性失败。
- 结论：停用词表到此为止，不再调词表/阈值。
- **重要**：`工具/search3/query_full_index_v2.py` 被 `rag/current/server.py` import；合入后 `rag/current/SHA256SUMS` 仍 7/7，但 7/7 只证明文件未变，**不再代表阶段一查询行为**；阶段一查询行为以 Q `fd9e535f…` 归档为参照。

## 6. I2 定量边界（只读核验，未实施）

- T0：去重前 `17/17`、近重复去重后 `14/17`；`T0_after_ask_citable=1/17` 仅是 `/ask` 引用约束下的可引用数，**不是重排上限**。
- 重排上限口径：`T1∩T0=14/17`，限定为“top-50 段落命中”，**不是 `/ask` 可引用**；T1 raw top30/50/80 = `14/16/16`，∩T0 = `12/14/14`。
- T2 top-5 文档段落含 gold `6/17`；T3 oracle `3/17`，可兑现 `2/17`。
- 停手主因：CPU 算力（40 对 seq512，278M `35.94 s` / 568M `73.44 s`；`/search` 距 345 ms 回归门余量 `89 ms`（距 500 ms SLO 余量 `244 ms`））；辅因：T3 oracle `3/17`、T2 `6/17` 太窄。
- 结论：本地神经精排不实施；Q/server/index 三元组不动。

## 7. I3 反事实收敛（只读，未实施）

- I3 结论：全部可实施反事实净增 `≤+1`（`/ask` 可引用 gold `53→54`），**未过 ≥3 门**；C3 依赖单域（`se-office.ruc.edu.cn`），控制组（earliest-rank）净 `0`。
- C1：17 净 `+1`、7 误拒净 `+1`，损失 `p2-013`，总数仍 `53`；C2：离线 top-5 丢 `p2-013,p2-066`（2 条），淘汰；C4：17 净 `+1`、误拒净 `+2`，损失 `p2-013`，总数 `54`，双机制不优先；ORACLE `62/80`，不可实施。
- 冻结三元组不动：server `3d4a4461…` / Q `850f5b4e…` / index/static `1faf72a2…`；I1 成绩 answered `72/80`、support `0.994286`、`/search` p95 `255.75 ms`。
- 证据：`rag/answer/i3_diagnosis.json`、`rag/answer/i3_diagnosis.md`。

## 8. 收口证据与口径分列（2026-11-29）

- **评估口径必须分列**：阶段一冻结为 server `3d4a4461…` + Q `fd9e535f…`，其 dev `14/17`、`11/17`、MRR `0.5343` 是离线段落重排 top-5（cap=2），不是 `/search` 文档级或 `/ask` citation；I0 在 Q `fd9e535f…` 下测得 p2 answered `67/80`、over `13`、support `0.980519`、citation `51/80`、`/search` p95 `287.74 ms`。
- **I1 后口径**：server `3d4a4461…` + Q `850f5b4e…`；dev `14/17`、`11/17`、MRR `0.544118`；p2 answered `72/80`、over `7`、degraded `1`、support `0.994286`、citation `53/80`、R@10 `74/80`、`/search` p95 `255.75 ms`。两组数字不得混写；`rag/current/SHA256SUMS` 7/7 只证明文件未变。
- **I4 交付层（仅副本）**：I4.1 附件端点 `5 命中/5 空/0 异常`，冷 p95 `8.741 ms`、热 `1.277 ms`；I4.2 句级高亮 `3/3` 命中数字或专名（3-gram ≥`0.35`）；I4.3 两段式首屏 `3/3 ≤1 s`（`154.998–445.227 ms`）；I4.4 附件卡 `3/3` 有附件渲染、`3/3` 无附件无块，同 sha1 仅 1 次请求；I4.5 从零起服 `4885 ms`、`3/3` query 200、附件非空。
- **现场 UI 演示**：使用独立副本 `rag/answer/i4_ui/run_demo.sh`（8767）；检索/生成核心与 `rag/current` 一致，仅新增附件直链、句级高亮、两段式真实进度。`rag/current` 未被改动；该副本不是交付基线。
- **I5/I6 均不合并**：I5.1 邻段句末截断影子对照 23 条，answered 两侧 `22/23`、support `1.0`，49 个真实截断尾仅消除 42 个；I6.1 四档稀有词覆盖全部破门（最优仍 point `86/109`、dev MRR `0.534314`）；I6.2 高 IDF AND 补池 `27/118` 前排翻转，但 L0 R@10 `74→71`、dev any `14→13`。运行链路保持 I1。
- **取消引用+放宽拒答联合对照**：p2 100 条同证据，B 同时去掉引用校验与强制拒答；answered `72→76`、over `7→4`、degraded `1→0`、B 超语料 `19/20`（唯一变化 `p2-085` 首句明示无账号密码仅 `status=answered`，`p=1.000`）；B `claim_support` 由 `deepseek-v4-pro` 判定 `107/107`（2 条 45s 超时剔除），分母不同不直接相减。
- **E2a 六条误拒只读归因**：仅读 2026-11-21 冻结版 server `9fb32d8c…` 的存档结果；6 条均 `generator_insufficient`，其中 gold 文档未召回 `3/6`（test-005/006/018），gold 已在 top-5 的段落/生成器不足 `3/6`（test-004/013/016）。不读 test 原题、不重跑。
- **P4 5 卡候选池与差额归因**：`53/80` 与 `61/80` 是 `/ask` 5 卡候选池命中率（I0 正文 `[n]` 实际引用命中为 `47/80`，I1 未存正文未测）；L2 `63/80` 到 5 卡 `53/80` 净丢 10 题源于 H58 后向吸收跳过独立建卡与镜像去重分叉；8 条 doc/para 差额中 5 条已并入 `citation.text`、p2-079 前段未扩入、p2-027/028 非相邻。
- **跨厂商裁判（补齐校准版）**：2026-12-12 用 3 家独立厂商 900 条并提高 `max_tokens=1024` 消除截断：覆盖率 `99.0%–100.0%`、多数投票 `300/300`（0 并列）；B/C/D κ 为 `0.541–0.559 / 0.678–0.782 / 0.487–0.560`，D 真假阳性（h∈neg 47）`6.5%–12.8%`（多数投票 `5/47=10.6%`，与 DeepSeek `6/47=12.8%` 同量级；原始 `12.2%–18.0%`；线上 `support` 放行 `6.1%–8.2%`），分任务模型间 κ A `0.578–0.847`/B `0.686–0.930`/C `0.834–1.000`/D `0.792–0.835`；A 组外厂仅支持 `0.687–0.830`（多数投票 `0.730`）提示同源裁判偏宽松。`gemini` 缺 3 条各在 A/C/D。11-29 `kappa_cross_provider.json` 为历史跳过态。
- **生成侧试探（#1/#2）**：两项均不合入；#1 Pass1 输出格式歧义（`n` 同时表示事实序号与卡号）未获有效检验，不重跑；#2 实验内硬门通过但净增 `+2 < 预登记 ≥3` 门；冻结三元组 server `3d4a4461…` / Q `850f5b4e…` / index `1faf72a2…` 不变。
- 证据：`rag/answer/i4_*.json`、`i5_1_shadow.json`、`i6_1_rare.json`、`i6_2_and_pool.json`、`ablation_no_citation.json`、`test_overrefusal_audit.json`、`kappa_cross_models.json`、`kappa_cross_models_report.md`、`kappa_cross_provider.json`（11-29 历史跳过态）。

## 8.1 P0 / P4–P7 与报告补章（2026-11-30 至 12-03，2026-12-12 补齐索引，2026-12-14 封板复验）

- **P0 运行区源码归档**：`rag/answer/p2_runtime/` 收 `c0_5_eval.py`、`c0_eval.py`、`c0_build.py`（与运行区逐字节同哈希；`c0_build.py` 23,107 B / `a310f14552e772e4…`，2026-12-14 补档）及两份 logs 脚本（哈希一致的不重复备份）；`rag/README.md` 运行区契约列 `server.py` 校验的 6 条路径与 3 个只读库，并给 `RAG_SERVER=` 直跑方式与 `cp -p` 布点命令。sha256 见 `rag/answer/p2_runtime_report.md`。
- **P4 引用两层**：段落精确 `53/80`（answered `53/72`）、文档级 `61/80`（`58/72`）；8 条差额中 5 条由 H58 后邻段并入、p2-079 前段未扩入、p2-027/028 非相邻；`key_point 80/80` 在 5 段拼接文本上饱和，仅作脚注，不替代主口径 `53/80`。
- **P5 演示副本文案**：`rag/answer/i4_ui/static/index.html` 的 PR 徽章标“不参与排序”、页脚注明“仅时间类查询用于降权”；副本 `SHA256SUMS` 7/7，`rag/current` 未动。
- **P6 DOC_W 永久关闭**：`DOC_W=1.0` 结构诊断 + 4 变体离线回放，dev 全部降至 `13/17`（B0 `14/17`），`citation` 峰值 `54/80` 未过 `56/80`，`gate=False`，不再开同类实验；见 `rag/answer/p6_doc_prior_ab_report.md`。
- **P7 显著性与 `/ask` 时延**：合并未成功作答（`refused+degraded`）`13→8` `(6,1) p=0.125`（`over_refusal p=0.03125` 系 `p2-037` 降级计入未误拒）；7 端点共线且 `n=80` 功效不足，均未显著；I1 `/ask` all100 `p50=4.94 s, p95=14.32 s`（80 可答 `p50=5.50 s, p95=16.08 s`）；见 `rag/answer/p7_significance.*`。
- **I 阶段报告补章与主报告同源对齐（2026-12-12）**：`rag/answer/报告_I阶段补章.md` 为 I 阶段专项细表；`rag/g2/报告_期末项目.md` 已于 2026-12-12 取消静态冻结并同步更新至最新全量口径（含 PageRank `α=0.0` 生产关闭、I 阶段 §12 全量扩展、P4/P7、8 项负结果与 12-12 跨三厂商 900 条 κ 复验），同时重算 `rag/g2/SHA256SUMS`（11/11 OK）。
- **跨厂商 κ 复验（2026-12-12 补齐校准版）**：3 家独立厂商 900 条；D 真假阳性 `6.5%–12.8%` 跨厂趋同，但 A 组外厂仅支持 `68.7%–83.0%`（多数投票 `73.0%`）提示同源裁判偏宽松、封面 `99.43%` 限定为同源口径；单任务模型间 κ 与 `max_tokens=1024` 消除 MNAR 见 `kappa_cross_models.{json,md}`。
- **时间节点**：第 16 周单人展示 3 分钟 + 1 分钟提问，序号 17（`课件/Week14-点击模型和无偏排序学习.pdf` p.60）。
- **2026-12-14 封板工程修复与交付复验**：`rag/current/server.py`、`rag/answer/i4_ui/server.py` 改为多级 PROJECT 探测并补 `c0_build.py` 预检；缺 LLM key 时告警并离线启动（`/health`、`/search` 200，`/ask` 200 `degraded`/`llm_not_configured`），`run.sh` 不再 exit 2；`i4_ui/run_demo.sh` 日志外移到 `${RAG_DEMO_LOG:-$HOME/search3_work/rag/logs/i4_ui_run.log}`；运行区 `~/search3_work/rag/app/server.py` 已同步。**仅工程可移植性/离线启动修复，未改动任何检索与评测逻辑。**
- **关键文件哈希（2026-12-14 实测）**：`rag/answer/p2_runtime/c0_build.py` `a310f145…`；`rag/current/server.py` `3b6625f4…`、`run.sh` `1ca5c414…`、`MANIFEST.md` `dfcddb67…`；`rag/answer/i4_ui/server.py` `628f1ec8…`、`run.sh` `1ca5c414…`、`run_demo.sh` `a1342449…`、`MANIFEST.md` `6d33c45d…`；`rag/g2/报告_期末项目.md` `6ed0ebc8…`；`rag/h6/report_data_card.md` `d8bb3834…`；PPT `e9af9942…`；`讲稿_3分钟.md` `d52272c4…`；`提问备答_1分钟.md` `fd617b91…`；`rag/SUBMIT.md` `a47f0b1f…`。
- **第 16 周展示与代码交付状态**：展示终稿为 5 页 PPT（Slide 5 已精简为“89 ms 回归余量（距 345 ms 门；距 500 ms SLO 余 244 ms）”，OOXML 复检 `testzip=None`、0 越界）+ `讲稿_3分钟.md`（严格 531 音节 / 示例口径 529，约 2:47–2:49；五页预算合计 2:49，P1 0:00–0:37）+ `提问备答_1分钟.md`（Q1–Q8，补 S1 预置判据与 p2-060 claim 级放行）；代码交付采用未压缩文件夹 `/mnt/e/大学学习/大三/大三第一学期/week16_code`（实测 1002 文件 / 约 92.8 MiB；74 份 `SHA256SUMS` 642/642 PASS；隐私扫描 `sk-…` / `Bearer <token>` / `_API_KEY=<值>` 均 0（`server.py` 仅保留请求头协议前缀字面量 `'Bearer '`）；无 `work4/.workbuddy/.git/*.env/*.sqlite/*.bak_*`）；`rag/run.sh` 离线透传 `rag/current/run.sh` 实测 `/health`、`/search` 200；全仓 75 份清单 647/647 PASS；8765–8768 无监听，/tmp 无残留。

## 9. 红线

- 不改 `rag/current/server.py`（2026-12-14 仅完成工程可移植性/离线启动修复，检索与评测逻辑未改）、`rag/current/static/index.html`、索引、sidecar、`entity_tree`、prompt、阈值。
- 不读 `queries_test.jsonl`；不覆盖 `queries_dev.jsonl`；不放 `/tmp`；不写 `/mnt/e` 数据区。
- 不新增阶段目录、不新建 `SHA256SUMS`；实验输出只进 `rag/answer/p2_*` / I 阶段产物。
- 一次只改一个机制；任何 I1+ 改动先过硬门，不过就回退到阶段一 Q `fd9e535f…` + server `3d4a4461…`。当前交付/演示口径为 I1 的 Q `850f5b4e…` + server 逻辑 `3d4a4461…`（2026-12-14 工程版文件 `3b6625f4…`，检索/评测逻辑等价），阶段一指标只作历史对照，不得与 I0/I1 三层混比。

## 10. 历史交接归档

- `项目文档/交接归档/交接_第二阶段_20261129.md`：I0 起步阶段的旧入口，已被本文件取代。
- `项目文档/交接归档/交接_新对话入口_20261129.md`：A–H 全表旧入口，已被本文件取代。
- `项目文档/交接归档/交接_项目收口_20261125.md`：H12/项目总入口旧快照，已被本文件取代。

## 11. 并行作业（不属于 I 阶段）

- 作业 4 相关性标注已于 2026-12-13 完成：`work4/IsukaShinji.xlsx`（350 条，sheet `query_doc`，`rel` 全为 0–4），三模型（claude-opus-5-5 / gpt-6-luna / gpt-6.3-astra）中位数判定，20 条高分歧不手工改；26 条不可达按 `work4/README.md` 注 2 判 0。状态与验收见 `work4/W4_STATUS.md`、`work4/review_report.md`；不影响 `rag/` 冻结三元组。

## 12. 第 16 周交付状态（2026-12-14 封板）

- **展示（15%）**：`期末展示/期末展示_增强校园搜索引擎_5页.pptx`（5 页，OOXML 复检 `testzip=None`、0 越界，表格 12.5pt、页脚 11.5pt；Slide 5 已改为“89 ms 回归余量（距 345 ms 门；距 500 ms SLO 余 244 ms）”）、`期末展示/讲稿_3分钟.md`（严格 531 音节 / 示例口径 529，约 2:47–2:49，P1 0:00–0:37）、`期末展示/提问备答_1分钟.md`（Q1–Q8，已补 Q2 345/500 口径、Q3 S1 预置 3/3 复跑判据、Q4 p2-060 claim 级放行）。
- **代码（10%）**：`rag/SUBMIT.md` 已补充未压缩交付文件夹路径（与可选 tar 命令并列），`server.py:181-185` 6 项预检口径已修正；交付文件夹 `/mnt/e/大学学习/大三/大三第一学期/week16_code` 实测 1002 文件 / 约 92.8 MiB，74 份 `SHA256SUMS` 642/642 PASS、0 失败；本次未生成 `.tar.gz`；全仓 75 份 647/647 PASS（CRLF 清单已规范化读取）。
- **可复现性**：`c0_build.py` 已归档 `rag/answer/p2_runtime/`；运行区契约 6 条路径齐全；无 key 离线启动 `/health`/`/search` 200、`/ask` 200 `degraded`；仓库与 /tmp 无 `.tmp/.part/__pycache__/jieba.cache/run_demo.log` 残留；8765–8768 无监听。

- **2026-12-16 Carbon 4 项 P0 终审清零（以本条为准，覆盖上方 12-14 展示数值）**：
  1. **P0-1（Q3 因果链）**：`提问备答_1分钟.md` Q3 删除“预置判据……绝非事后改门”，改为诚实因果链：`i1_phaseb` 脚本硬门要求 `degraded=0`，因 `p2-037` 云端偶发 `parse_error` 触发自动回退；鉴于 S1 仅改检索停用词、机制上不可能破坏生成 JSON 语法，人工复跑 3/3 确认属云端抖动后在 `i1_merge` 豁免合入；**主表严守首轮原始 `72+7+1` 与 `p=0.125`，绝不用复跑结果篡改主表**。
  2. **P0-2（Q4/Q5/Q6 口径 + PPT 字号版面）**：Q4 末尾补“claim 级放行合理，但前端未剪除该冗余未支撑 `[n]` 角标属已知工程瑕疵”；Q5 补明 `174/175（99.43%）` 是线上同一守门员 `deepseek-v4-pro` 筛后幸存集门禁自洽读数（单引用未过审句已被拒答踢出分母），并非独立事后评测，独立跨厂核验水位看阶段一 A 组外厂多数投票（`73% support + 12% partial + 15% unrelated`，三外厂拒绝率 `17.0%–31.3%`），且 `i1_phaseb` 未落盘回答正文故未对这 175 条重跑外厂；Q6 改为“助教 753,315 总清单**内**有 52,774 条（7.0%）无正文 C 类课程大纲页未入 54.5 万可检索库”。PPT Slide 1 改“100% 生成端拦下 · 超语料零误答”；Slide 4 表格正文/表头 14pt、右侧卡片正文 14pt、脚注 12.5pt、页脚 11.5pt（7 行各 540,000 EMU、表高 3,780,000 EMU，表底 `4,932,144` 距脚注卡 `57,856` EMU、脚注卡底 `6,163,056` 距页脚线 `164,592` EMU）；Slide 5 全部 7 条 bullet 正文 14pt，改“（54.5 万索引外另有 52,774 条 C 类页）”与“远超 500 ms 红线余量 244 ms”；全 5 页 OOXML `testzip=None`、0 越界/0 文本溢出/0 前景框重叠。
  3. **P0-3（1 分钟两段式）**：Q1–Q8 全部改为 `【25 秒首答（≤90 音节）】` + `【追问补充】`；Q3/Q4/Q5 首答实测 64/79/84 音节（均 ≤95）。
  4. **P0-4（讲稿口播歧义）**：P4 改“八十道可答题上”“命中八十中五十三”，P5 改“上限在附件与算力”；严格中文口播音节 534（P1 117 / P2 100 / P3 87 / P4 113 / P5 117），按 190 音节/分约 2:49（2:48.6），≤538 且留 ≥10 秒缓冲。
  5. **同步与哈希（2026-12-16 实测）**：未压缩交付目录 `week16_code` 已覆盖同步 5 文件（未拷入 `项目文档/`、`work4/`，未生成 `.tar.gz`）；PPT `4ab3d70b…`（`4ab3d70b8d6dd764e723498dcfbd9cfaebb0fce9b16d9f2e365705f7efc58534`）、`讲稿_3分钟.md` `2c9beae0…`、`提问备答_1分钟.md` `01546750…`、`rag/SUBMIT.md` `6cd51bf5…`；`rag/` 74 份 `SHA256SUMS` 642/642 PASS 零变更；仓库无 `.tmp/.part/__pycache__` 残留；未 `git commit/push`。

## 13. 2026-12-19 演示前端 i4_ui v2 升级（非基线）

- **范围**：v2 初版仅改 `rag/answer/i4_ui/static/index.html` 单文件（96,731 B / 2,241 行；最终版见文末晚补记）；`rag/answer/i4_ui/server.py`（v2 初版 `628f1ec8…`，最终版见文末）、检索/排序/评测逻辑与 `rag/current` 冻结三元组（`3d4a4461…` / `850f5b4e…` / `1faf72a2…`）均零改动。
- **升级要点**：人大红宣纸 / 学术暗夜双主题（`localStorage` 记忆）；问答态 sticky 双栏工作台 + 动态 SVG 证据连线 + 左栏「本次核验摘要」，仅 `answered` 且 `claims.length>0` 显示「阅读视图 / 逐句核验」；四阶段真实遥测带（检索/生成/裁判耗时、生成与裁判模型、机制触发徽章、三态印章）；搜索态 7:3 透视侧栏（检索遥测、校内子站分布筛选含占比条、发布年份柱状图），主容器 `min(1240px, calc(100% - 40px))`；`*.ruc.edu.cn` 子域中文映射（未命中直显 hostname，删除“子站”拼接）；15 组 H42 实体树消歧规则抽屉（数据与 `entity_tree.json` 深度一致）；4 个实测演示胶囊；标题/摘要关键词 `<mark class="q-hit">` 安全 DOM 高亮（无 `innerHTML`）；零外网 CDN；保留 `I4.2_MATCHER_BEGIN/END`、`window.I4Highlight`、PR“不参与排序”、`CURRENT_YEAR = 2026`。
- **验收**：`node --check` 两个 `<script>` 块 OK；39 个 DOM id 无缺失引用；`http://` / `https://` / `<link>` / `<script src>` / `@import` 均 0；`零幻觉` / `100%准确` / `15 学院` / ` 子站` 均 0；实体树 15 组与 `entity_tree.json` 深度相等；Windows 侧子域映射与高亮函数自测通过。
- **清单与哈希**：`rag/answer/i4_ui/SHA256SUMS` 7/7 OK；`static/index.html` `ebd7f6124b931c9247a19672b9735e86805ceaecb00964b64c99c2cea8df6847`；`i4_ui/MANIFEST.md` `9ef76bc97beed1563459c094015900a96bb317ff918baf65d959e44f11454412`；`i4_ui/SHA256SUMS` `5bb1a8b715fb11b284d454cca154994812e7f1f7c2fdeaceb0daf5d83fba55cf`；`rag/SUBMIT.md` `65f9c09ec458c03428344ade19bae1a3e0eced3f758d5dc0a134efcbe9a85205`。`rag/` 74 份清单 642/642 PASS、0 失败；`rag/current` 7/7、`rag/g2` 11/11。
- **交付目录**：上述更新文件已同步覆盖至未压缩交付目录 `E:/大学学习/大三/大三第一学期/week16_code/`（未拷入 `项目文档/`、`work4/`，未生成 `.tar.gz`，未 `git commit/push`）。

- **2026-12-19 v2.1 补记（以本条哈希为准）**：
  - 本地提交 `7781f23`（6 文件，不含 `智能信息检索启动文档.txt` / `.workbuddy/` / `work4/`；`index.html` 仍被 `.gitignore` 的 `*.html` 忽略）。
  - 微人大 `v.ruc.edu.cn` 核查：544,615 索引清单中 299 条（助教清单 318 条：A 311 + C 7），299 份 HTML 中 295 份为未登录 SSO 壳页（`登录 - 中国人民大学` 281 + `账户登录` 14，另帮助 2 / 404 1 / 注册 1），无登录态正文；链接图 PR 第 6（PR=2447.17，入度 167,863）。决策：不爬登录态微人大、不做全量/增量补爬，保持 10-23 冻结语料与评测口径零变动。
  - 演示环境经 `RAG_ENV_FILE=~/.config/rag_llm_demo.env`（原 `rag_llm.env` 不动）与 `RAG_LLM_JUDGE_*` 热切裁判 `deepseek-flash → gpt-6.3-astra`（`judge_independence=cross_provider`；`claude-sonnet-5-5` 当日 403 不可用，选用 12-12 覆盖率 99.7% 的 `gpt-6.3-astra`）；离线报告 / PPT 第 4 页仍以 `deepseek-flash → deepseek-v4-pro` 封板结果为准，热切仅作运行时演示。
  - 前端 v2.1：按方案 A 移除「全部演示样例」侧滑抽屉，改为首页搜索框下方内嵌 5 组功能标签演示区（`推荐演示 (4)` / `条件与流程 (4)` / `时效与历史 (2)` / `主动拒答 (3)` / `附件与搜索 (2)`，覆盖全部 13 条去重样例，零 `阶段一` / `demo.md` / `dev-xxx` 内部编号，零 `innerHTML`）；保留右上「实体树消歧规则 (15 组)」轻抽屉；`SUBDOMAIN_DEPTS` 补 `v: '微人大'`。新哈希：`static/index.html` `415c41772e43291cc505780aba65eb7f3090de9d198d03d1a7024c0ddd73fd94`（101,309 B / 2,341 行）、`i4_ui/MANIFEST.md` `283194e0263b6d243c60400434a849e4f7409807327ff2fca6f3816d8be90fbe`、`i4_ui/SHA256SUMS` `b2ff4c6f125748704e8904652086a9e7bb30699fa47c2106adffbb29625b38b9`；`i4_ui` 7/7、`rag/` 74 份 642/642 PASS。

- **2026-12-19 晚补记（Tier 1 + Tier 2-A/2-B 审计修复、I7 门禁与 /search M3b，仅非基线演示副本）**：
  - **审计修复**：`i4_ui/server.py` 仅做后端 Tier 1 + Tier 2-A/2-B 修复（`and_hits` 透传；`/attachments` GBK 解码 + 文件名 `unquote` + 404 脱敏；`/page` 重定向仅允许 `ruc.edu.cn`；缓存异常不落盘；`self_judge` 判定、超时归类、解析容错、空内容重试、结构性引语与标题词法护栏等），`static/index.html` 同步修复降级展示、SVG 连线滚动重绘/`hideLinkVisual`、区间合并高亮、OR 三态说明、`AbortController`+`requestSeq`、附件缓存失败回删、长条款展开、`unsupported_claim` 诊断折叠、年柱联合筛选、`hidden` 过滤与同题重复页折叠等；`rag/current`、`rag/g2`、`工具/search3` 与全部冻结三元组零改动。
  - **I7 门禁**：I7（离线 + 影子 L3）结论为不开启，不新增代码或数据；检索/重排线保持封板关闭，任何新机制需先建新基线再单独 A/B。
  - **M3b（仅 i4_ui `/search`）**：新增 `rerank_search_docs_title_cov(rows, used, penalized_shas=None, weight=0.30, min_cov=0.60, min_terms=3)`，在时间/短语/实体树/实体冲突重排后、同文去重前执行；跳过 `len(used)<3`、空标题与 `penalized_shas`（时间/实体降权行 + conflicts）行；`cov>=0.60` 时 `factor=1+0.30*cov`，`/search` payload 增 `title_cov_rerank`；`/ask` 与 `rag/current` 未动。离线 4 断言通过（`-12.0→-15.6` 越过 `-14.0`；豁免 `skipped_penalized=1`、无豁免反证 `-14.3`；短查询与空标题跳过）。
  - **最新哈希**：`i4_ui/server.py` `7a83ba0a1b9897600b7e5b00b99cf7f480eeb9ed1ddafe4e32d7e4fa48782aea`（150,071 B / 3,388 行）、`i4_ui/static/index.html` `aaccb14a513f359a3506f5b960a790e422af8c0afda6cfa76ba4c076dff5ccc7`（115,894 B / 2,682 行）、`i4_ui/MANIFEST.md` `9741f6b502a5e31a60b58f81200de17f3c1e8eaad6c91ed1a0b4490b980d7f38`（26,260 B）、`i4_ui/SHA256SUMS` `20013dac08b4d5938f57c2d4812f142ba59a580a00952c92d28f864a551757f8`（551 B）、`rag/SUBMIT.md` `97de19e104f6f022c97401c4d3c7e2a2bccd1b6050f1c5ccd3e538ce5c01c3a2`（12,729 B）。
  - **验收**：`i4_ui/SHA256SUMS` 7/7 PASS；`rag/` 74 份 642/642 PASS；`rag/current` 7/7、`rag/g2` 11/11 零改动；隐私扫描 0 命中；无 `.tmp/.part/__pycache__` 残留；6 文件已双边同步交付目录并逐字节一致；未生成 `.tar.gz`，未 `git commit/push`。
- **2026-12-19 晚二轮补记（仅演示前端 `static/index.html` 三项修复，仍非基线副本）**：
  - **健康状态竞态与自愈**：`requestJson(path, timeoutMs, options = {})` 增 `trackActive = options.trackActive !== false`，仅 `trackActive` 为真时写入/清理 `activeController`；`initHealth()` 以 `requestJson('/health', 8000, { trackActive: false })` 调用，避免加载期 `/health` 覆盖导致用户查询被误 abort 或红点卡死；成功/失败分支显式互斥移除旧状态类；新增 `ensureHealthOnline()` 在任一 `/search` 或 `/ask` 成功返回后自动恢复绿点，`#healthBox.err` 点击重试并 `cursor: pointer`。
  - **场景与子域**：`SCENARIO_TABS` 的 `时效与历史` 首位新增 `商学院 2027 MPAcc 简章`（`问答·最新`，组内 3 条为 最新→过期标→历史；5 组共 16 条展示项 / 14 条去重样例）；`SUBDOMAIN_DEPTS` 补 `mpacc: '商学院 MPAcc'`。
  - **未来年与跨期口径**：新增 `CORPUS_CUTOFF = '2026年10月23日'` 与 `hasFutureYear(q)`（`/(?:202[7-9]|20[3-9]\d)\s*年?/`）；`refuseReasonDetail(data, query)` 对 `time_sensitive` 及未来年 `generator_insufficient`/`no_evidence` 返回含截止日与跨期活动的拒答说明（`unsupported_claim` 原精细文案不变）；`renderVerifySummary` 对 `answered` 且未来年追加「快照口径：语料截止 2026-10-23（跨期后续变动以官网为准）》且不拦截作答。
  - **静态验收**：两个 `<script>` 块 `node --check` 均 OK；`i4_2_highlight_check.js` 3/3 通过；DOM id 缺失 0；`http://`/`https://`/`<link>`/`<script src>`/`@import` 均 0；禁用词（零幻觉/100%准确/15 学院/子站拼接）0；PR「不参与排序」保留；Node 逻辑断言 4 项通过（`hasFutureYear('2031年本科招生章程')=true`、`hasFutureYear('2026年复试')=false`、未来年 `generator_insufficient` 文案含 `2026年10月23日` 与 `跨期活动`、`deptLabel('mpacc.rmbs.ruc.edu.cn')='商学院 MPAcc'`）。
  - **最新哈希**：`i4_ui/static/index.html` `d73646cf986b7826b4038c6c2681e02386acb50ee42082e694893463089f35e1`（117,447 B / 2,713 行）、`i4_ui/server.py` 未动仍 `7a83ba0a1b9897600b7e5b00b99cf7f480eeb9ed1ddafe4e32d7e4fa48782aea`（150,071 B / 3,388 行）、`i4_ui/MANIFEST.md` `6e011a422d40af8b31a478ac4e803b34d73124e8ced096ec08bf29cd8fcfc9ad`（28,212 B）、`i4_ui/SHA256SUMS` `4b823b5a8d728147285a6d67b25b106893f7d0a87ce27556bcd8590a16fcebc3`（551 B）、`rag/SUBMIT.md` `beed52adc66c8866444e7a09df70efa68d4d54c02b23f3e2da790332c56e665c`（14,305 B）。
  - **验收与同步**：`i4_ui/SHA256SUMS` 7/7 PASS；全仓 `rag/` 74 份清单 642/642 PASS；`rag/` 实测 963 文件 / 96,349,344 B（约 91.9 MiB）；5 文件（index.html、MANIFEST.md、SHA256SUMS、rag/SUBMIT.md、交接_I阶段_入口.md）覆盖同步交付目录并双边 SHA-256 一致；未生成 `.tar.gz`，未 `git commit/push`。
- **2026-12-19 晚轻收尾补记（仅演示前端样例/子域与备答 Q6 追问补充，非基线副本）**：
  - **演示前端 `static/index.html`**：`SCENARIO_TABS` 的 `时效与历史` 首位由「商学院 2027 MPAcc 简章」替换为已过 I1 实测必答的 `p2-014` 样例「数字人文 2026-09 活动时段」（`问答·最新`，q=`数字人文研究中心2026年9月19日活动分为哪些时段，参加者全天最多可选几场？`；组内 3 条仍为 最新→过期标→历史，5 组共 16 项 / 14 条去重样例）；`SUBDOMAIN_DEPTS` 新增 `dh: '数字人文研究中心'`，保留 `mpacc: '商学院 MPAcc'`；上一轮红点自愈修复与 `CORPUS_CUTOFF`/`hasFutureYear` 逻辑未动。
  - **备答**：`期末展示/提问备答_1分钟.md` 仅在 Q6【追问补充】末尾追加一句局限说明（语料为 2026-10-23 静态快照；来源卡优先校网原始 URL 跳转，若 URL 不变但校网后续修订可能出现漂移，卡片同时提供“本地存档”对照；仅含一句话外链跳转的通知页无法沿外链多跳抽取正文）；Q6【25 秒首答】与其余内容零改动。
  - **静态验收**：`node --check` 两脚本块 OK；`i4_2_highlight_check.js` 3/3 通过；DOM id 缺失 0；`http://`/`https://`/`<link>`/`<script src>`/`@import` 均 0；禁用词（零幻觉/100%准确/15 学院/子站拼接）0；PR「不参与排序」保留；`deptLabel('dh.ruc.edu.cn')='数字人文研究中心'` 且 `deptLabel('mpacc.rmbs.ruc.edu.cn')='商学院 MPAcc'` 保留。
  - **最新哈希**：`i4_ui/static/index.html` `33b443a748fa4dcae3d705a1960f26ffdef202ec1c74716181efdcbe5b62b309`（117,465 B / 2,713 行）、`i4_ui/server.py` 未动仍 `7a83ba0a1b9897600b7e5b00b99cf7f480eeb9ed1ddafe4e32d7e4fa48782aea`（150,071 B / 3,388 行）、`i4_ui/MANIFEST.md` `e363ec04bb1bb5dc13bf811a3b13756e74f05c504adaf8cfb337c691d4714851`（29,143 B）、`i4_ui/SHA256SUMS` `55d78a0b3832dbb2ba87342dad777394e8f1e26420c92028d5097bfe54717c8d`（551 B）、`rag/SUBMIT.md` `d0d7202bdd9dac99c4e2c7865a41fc643a8e6a76fd06dc01306748441d2af106`（15,473 B）、`期末展示/提问备答_1分钟.md` `691f34c344d6e3ab8efb9464272bfd1ba37fd2d4b34444d7492f0703ddfb6fb6`（9,060 B）。
  - **验收与同步**：`i4_ui/SHA256SUMS` 7/7 PASS；全仓 `rag/` 74 份清单 642/642 PASS；`rag/` 实测 963 文件 / 96,351,461 B（约 91.9 MiB）；6 文件（index.html、MANIFEST.md、SHA256SUMS、rag/SUBMIT.md、交接_I阶段_入口.md、期末展示/提问备答_1分钟.md）覆盖同步交付目录并双边 SHA-256 一致；未生成 `.tar.gz`，未 `git commit/push`。
- **2026-12-19 终版收口补记（PPT 第 3 页内嵌 30 秒实机演示视频 + 讲稿 P3 同步）**：
  - **PPT**：`期末展示/期末展示_增强校园搜索引擎_5页.pptx` 第 3 页内嵌 `ppt/media/media1.mp4`（7,185,378 B，1920×1022 H.264 yuv420p 无音轨，约 29.70 s）；PPT 实测 8,124,396 B（约 7.75 MiB），SHA-256 `0664ad5710fe49b3a34c87723673802982aefe5be12d8e71b9369443965b5d8d`。
  - **讲稿**：`期末展示/讲稿_3分钟.md` 第 3 行统计同步为 533 音节（P1 117 / P2 100 / P3 86 / P4 113 / P5 117），按 190 音节/分钟约 2 分 48 秒（2:48.3）；第 15 行标题改为「第 3 页：系统界面与 30 秒实机演示（1:09 – 1:37 · 28 秒 · 86 音节）」；第 17 行 P3 正文替换为 30 秒实机演示口径；第 31 行应急删减点 #1 改为 P3 删 15 音节，跳过“回搜索可展开重复折叠与附件直链，”直接接“故障时自动降级。”；其余不变。SHA-256 `95410d9288556f17cec3c24700642aa94925d2b518d4b500f705d29176ad2555`（2,976 B / 32 行）。
  - **最新哈希**：`rag/SUBMIT.md` `97ca44b251115e7afa7aea319c38c1ee4a00519910c3dc5ab4c16742d48888cf`（16,389 B）；`期末展示/提问备答_1分钟.md` 未动仍 `691f34c3…`（9,060 B）；`rag/` 实测 963 文件 / 96,352,377 B（约 91.9 MiB）；三件套合计 8,136,432 B（2026-12-19 实测）。
  - **验收与同步**：4 文件（PPT、讲稿、rag/SUBMIT.md、交接_I阶段_入口.md）覆盖同步交付目录并双边 SHA-256 一致；全仓 `rag/` 74 份清单 642/642 PASS；无 `.tmp/.part/__pycache__` 残留；未生成 `.tar.gz`，未 `git push`。
- **2026-12-19 最终锁稿（讲稿 513 音节 / 舞台 2:39–2:49）**：
  - `期末展示/讲稿_3分钟.md` 全文替换为 17 行最终锁稿，精确口播读法 513 音节（P1 99 / P2 95 / P3 72 / P4 112 / P5 135）；因 P3 内嵌 29.7 秒无声实机录屏，舞台实际总时长：205 音节/分约 2 分 39 秒（留 21 秒缓冲）、190 音节/分约 2 分 49 秒（留 11 秒缓冲）；目标卡点 P1 0:00–0:30、P2 0:30–0:59、P3 0:59–1:29、P4 1:29–2:03、P5 2:03–2:45；页内应急删减 P4 过 2:00 省约 6 秒、P5 过 2:38 省约 7 秒。SHA-256 `671fca93796df3de2a8e75eaa479c8605f3e8857324840f9780782302412ddcf`（2,996 B / 17 行）。
  - `rag/SUBMIT.md` 已同步最终锁稿口径与三件套合计 8,136,452 B（PPT 未动仍 `0664ad57…` / 8,124,396 B 约 7.75 MiB；备答未动仍 `691f34c3…` / 9,060 B），SHA-256 `b30327245b818453aed724b01322132b250094ff28faa5fb075bd71a0829c827`（17,251 B）；`rag/` 实测 963 文件 / 96,353,239 B（约 91.9 MiB）。
  - 3 文件（讲稿、rag/SUBMIT.md、交接_I阶段_入口.md）已覆盖同步交付目录并双边 SHA-256 一致；全仓 `rag/` 74 份清单 642/642 PASS；无 `.tmp/.part/__pycache__` 残留；未执行 `git push`。
- **2026-12-19 精简排版同步（讲稿与备答）**：`期末展示/讲稿_3分钟.md` 保持用户精简排版原文（19 行 / 1,688 B），SHA-256 `1065e5d2e99587739add1e48e61ae98eaedfa8071dd1de8ddd6002be15c4458d`；`期末展示/提问备答_1分钟.md` 保持 `# Q&A` 表格精简版原文（15 行 / 9,197 B），SHA-256 `f897e9701c30c61aedfc5c2f87fff19cca234b0a49edb24e9a70a5954b443eb5`；`rag/SUBMIT.md` 已刷新为 `77bbe9e96e487618fbef07ea0da866095a40e0b0cbb7698767ebf77dc6a94226`（17,869 B）；`rag/` 实测 963 文件 / 96,353,857 B（约 91.9 MiB）；三件套合计 8,135,281 B。两文件原样覆盖同步交付目录，更新后的 `rag/SUBMIT.md` 与 `交接_I阶段_入口.md` 同步交付目录并双边 SHA-256 一致；全仓 `rag/` 74 份清单 642/642 PASS；无 `.tmp/.part/__pycache__` 残留；未执行 `git push`。
- **2026-12-19 6 页定稿（PPT 拆分更名 + 讲稿扩写 + 备答补 55.8% 日期覆盖）**：`期末展示/IsukaShinji_增强校园搜索引擎.pptx`（替代旧 5 页 `期末展示_增强校园搜索引擎_5页.pptx`；P1–P4 与第 3 页内嵌 `ppt/media/media1.mp4` 零改动，仅页码更新为 `02–04 / 06`；原 P5 拆分为 P5「跨厂商复验与 8 项策略负结果」与 P6「系统局限、演进方向与参考资料」），实测 8,065,415 B（7.69 MiB），SHA-256 `a0e4b61ee78222e5033d148db2f1b78525dd68a2d28b3ed7c515e842713700a6`；`期末展示/讲稿_3分钟.md` 3,168 B，SHA-256 `c6b230085d727e39bcdfdb6c70a97f7e20fbb56c01b782a65462835ebed873c4`；`期末展示/提问备答_1分钟.md` 9,648 B，SHA-256 `073c8372055f635ec8f7be7759ab732dc9de348650d7829b93f5aa9cc3e2b19c`；三件套合计 8,078,231 B，已同步交付目录（并移除旧 5 页 PPT）。
- **2026-12-19 展示文件哈希补记**：`期末展示/提问备答_1分钟.md` 10,082 B，SHA-256 `fd1e5d129db5ff45b246d0704a233a66128d6b64097582b0b54fb1f41b0d44be`；`期末展示/IsukaShinji_增强校园搜索引擎.pptx` 8,065,437 B，SHA-256 `9ddc2a20e9797a85c00d1ca4c046a3232733ca2bacc6870982ad9642c45cae25`。
- **2026-12-29 全课程结项补记**：期末展示与未来课堂两项最终提交（`期末提交/大作业/`、`期末提交/搜索引擎/`）均已完成，作业 3 官方 157 题成绩已归档（`run1`: NDCG@5 `0.4937` / MAP@5 `0.7875`；`run2`: `0.4973` / `0.7922`），冻结基线 `rag/current/`、`rag/g2/` 与全仓 74 份 `SHA256SUMS` 均未改动；详见 `项目文档/期末项目_任务板块.md` §92 与 `项目文档/全过程记录/13-期末RAG项目.md` §100.57。
