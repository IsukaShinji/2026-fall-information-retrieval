# 提交清单与体积

## 交

- 代码：`rag/`（README、run.sh、eval.sh、d0–f1、h2–h36、`rag/answer/` 的 h37–h65、I0–I6、P0–P7 报告/脚本/证据、g1 复算脚本）；`rag/` 约 91.9 MiB（96,353,857 B，2026-12-19 实测；963 文件），精确值以 `du -sb rag/` 为准；运行入口统一为 `bash rag/current/run.sh`。
- 报告：课程报告（G2）与 `rag/*/*_report.md`、契约文件。
- 演示：`rag/demo.md` + `rag/f0/screenshots/`、`rag/f1/screenshots/`、`项目文档/截图/`（索引 `项目文档/截图/截图索引.md`）。
- 证据：`rag/*/*.json`、`*.jsonl`、`SHA256SUMS`、`rag/g1/eval_out/`；来源链接含 `/page?sha1=` 在线优先与 `/archive?sha1=` 本地存档，无正文文档回退 doc 提示页。
- H39–H41 收口记录：`rag/answer/STOP.md`、`NEXT.md`、`h37–h41` 归因/A/B/splitter/去重证据；`rag/h39_report.md`；H39–H41 当时 server `3d436cd1…`（VERSION `h41-20261128`）、静态页 `31ece41c…`；H41 重复对 `18→0`、answered `16/18`、support `49/49=1.0`；H38-C3 哈希沿革 `b048f3fb…`。
- H42 同哈希证据：server `3d436cd1…`、support `57/57=1.0`（H43 实测）、demo `8/8`、镜像去重 `18→0`；产物为 `rag/answer/h42_demo.json` 与 `rag/answer/h42_report.md`。
- H48–H52：来源卡引用分区与同文档标注（前端，index `1faf72a2…`、`/ask` 115s）；H50 最终验收两项低于基线；H51 短语/实体互斥、judge 45s，实体 `6/6`、dev `14/17`、时间 `10/10`、F0 `4/4`、answered `16/18`；demo `8/8` 见 `rag/answer/h51_demo/`；server `efdfbb58…`、VERSION `h51-20261128`；H54/H55 补 OR 提示与 `/search` `semantics` 字段。
- H58–H61：H58 `/ask` 邻段扩展（dev-004 `refused→answered`、claims 4、support 4/4）；H59 `/search` 完全同文去重（grs/gs 单条、50 候选移除 6、输出仍 10）；H60 demo 第 7 条预期改 answered；H61 server `efdfbb58…`、index `1faf72a2…`，dev `14/17`、MRR `0.5343`、answered `16/18`、时间 `10/10`、F0 `4/4`、demo `8/8` 差异 0、实体 `6/6`；总表 `rag/answer/h61_report.md`。
- I 阶段收口（2026-11-29）：`p2_evalset.jsonl` 100 条（SHA `a759ec2d…`）+ I0 三层基线 + I1 停用词 S1（Q `850f5b4e…`）+ I2/I3 负结果；I1 answered `72/80`、over `7`、support `0.994286`、citation `53/80`、`/search` p95 `255.75 ms`；dev `/ask` 复验 `17/18`、support `55/55=1.0`、degraded `0`；汇总 `rag/answer/i_stage_summary.md`。
- I4–I6（2026-11-29）：I4.1–I4.5 全部通过，交付层只在独立副本 `rag/answer/i4_ui/`（附件直链、句级高亮、两段式进度、附件卡、`run_demo.sh`）；I5.1 邻段截断不合并，I6.1/I6.2 均未过门；汇总 `rag/answer/i4_i6_summary.md`。现场演示 `bash rag/answer/i4_ui/run_demo.sh`，其检索/生成核心同 `rag/current`，副本不是交付基线。
- P0–P7（2026-11-30 / 12-03 / 12-12 / 12-14）：P0 运行区源码归档 `rag/answer/p2_runtime/`（12-14 补 `c0_build.py`） + `rag/README.md` 运行区契约；P4 `/ask` 5 卡候选池 `53/80`（段落）/`61/80`（文档），I0 正文 `[n]` 命中 `47/80`；P5 `i4_ui` 文案与清单 7/7；P6 `DOC_W` 永久关闭；P7 合并未成功作答 `13→8` `p=0.125`（功效不足无显著），I1 `/ask` all100 `p50=4.94 s, p95=14.32 s`；补章 `rag/answer/报告_I阶段补章.md`。
- 答辩补充证据：取消引用+放宽拒答联合对照 `ablation_no_citation.json`（answered `72→76`、超语料 `20/20→19/20`、`p2-085` 首句明示无账号密码仅 `status=answered`）；E2a 六条误拒只读归因 `test_overrefusal_audit.json`（冻结 server `9fb32d8c…`）；跨厂商 κ（2026-12-12 补齐校准版，`max_tokens=1024`）覆盖 `99.0%–100.0%`、多数投票 `300/300`，D 真假阳性 `6.5%–12.8%` 跨厂趋同，A 组外厂支持 `68.7%–83.0%` 提示同源裁判偏宽松；11-29 `kappa_cross_provider.json` 为历史跳过态。
- 环境：Python 3.12 venv（jieba、openpyxl）；LLM key 只在 `~/.config/rag_llm.env`，不提交；跨厂商中转站密钥位于 `~/.config/rag_llm_cross.env`（NTFS ACL 仅本机用户与管理员可读），不提交。

## 不交（体积原因）

- 段落库 `~/search3_work/para_index_v1/para.sqlite`：**8.33 GiB**（8,947,134,464 B）。
- doc 索引 `~/search3_work/full_index_v2/full_index_544615_simhash.sqlite`：**2.00 GB**（2,001,960,960 B）。
- 原始 HTML `~/search3_work/html/`：**631,350 文件 / 26.75 GB**（26,745,344,332 B）。
- `manifest_full_544615.csv` 与 PR 表：随数据目录，不入库。

## 重建入口与耗时

| 产物 | 入口 | 实测 |
|---|---|---|
| doc 索引 544,615 / 2,001,960,960 B | `工具/search3/build_full_index_v2.py`（8 进程 + 单写入者） | 1,806.5 s（30.1 min） |
| 段落库 535,052 / 3,821,423 / 8,947,134,464 B | `~/search3_work/para_index_v1/c1_build.py`（复用运行区 `~/search3_work/rag/c0/c0_build.py` 切块器；已归档 `rag/answer/p2_runtime/c0_build.py`，23,107 B / `a310f14552e772e4…`，按 README 运行区契约 `cp -p` 布点） | 18.30 min，487.4 docs/s |

重建前提：`~/search3_work/html/`（631,350）、`manifest_full_544615.csv`、`gap_classification.csv` 与 2022/2024/2025 标注 xlsx（`search3/work3/`）。

## 校验

`rag/` 下各阶段目录的 `SHA256SUMS` 均为逐文件 SHA-256；交付清单数量与校验结果见 `rag/EVIDENCE.md`；`bash rag/eval.sh` 可离线复算 59 项指标。

## 阶段归档与启动

- 阶段列表：`h2 h2a h2b h3 h4 h5a–h5j h6 h7 h7_1–h7_3 h8 h9 h10 h11 h11_1 h11_2 h12 h13 h14 h15 h16 h17 h18 h19 h20 h21 h22 h23 h24 h25 h26 h27 h28 h29 h30 h31 h32 h33 h34 h35 h36`；后续 h37–h65 收口证据在 `rag/answer/`（阶段一已于 2026-11-29 冻结）。
- 启动：`bash rag/current/run.sh`（`rag/run.sh` 为薄包装）；`/page` 与 `/archive` 命令见 `rag/README.md` 与 `rag/current/MANIFEST.md`。

- H62/H63（2026-11-29）：server `3d4a4461…`；`/ask` 邻段上限 `500`；answered `17/18`、support 1.0（62–63 claims，随生成波动）、`/search` 30 轮 p95 `287.74 ms`；H63 coverage 复跑 `judge_covered=22/51`、demo `8/8`。
- H64/H65 阶段一收口（2026-11-29）：仅改文档，代码零改动。清单口径（2026-12-12 复核）`rag/` 74 份 642 条 + `search3/提交_20261124` 1 份 5 条 = 75 份 647 条（含 2 条注释）；server `3d4a4461…`、index `1faf72a2…`、current `7/7`、8765/8766 无监听。I 阶段已收口，入口 `交接_I阶段_入口.md`。

## 第 16 周 OBE 代码提交终版（2026-12-13，2026-12-14 封板复验）

- **交付范围**：`rag/`（代码 + 报告 + 证据，约 91.9 MiB / 96,353,857 B，2026-12-19 实测）、`期末展示/`（5 页 PPT 含内嵌 30 秒实机演示视频 7.75 MiB + 3 分钟讲稿 513 音节 + 1 分钟备答，三件套 8,135,281 B，2026-12-19 实测）、`工具/search3/`（239.4 KiB / 245,196 B；`server.py:181-185` 共 6 项启动预检，含 `rag/answer/p2_runtime/c0_build.py`；`query_full_index_v2.py` / `run_pilot_1000.py` / `build_full_index_v2.py` 缺一即 `SystemExit`；排除 `*.bak_*`）、根目录 `交接_I阶段_入口.md` 与 `AGENTS.md`。
- **不打包**：`work4/`（作业 4 独立上传 OBE）、`.workbuddy/`（本地记忆）、`.git/`（123 MB）、`课件/`（31 MB）、`阅读材料/`（23 MB）、`去年经验/`（25 MB）、任何 `*.sqlite`、`*.env`、`*.bak_*`、`__pycache__/`、`*.pyc`、`*.tmp`、`*.part`、`jieba.cache`。**保留**：4 个已被 SHA256SUMS 登记的 `.log`（`rag/f1/f1_v2_run.log`、`rag/g1/eval_run.log`、`rag/g2/demo_run.log`、`rag/h1/h1_build.log`）与 `rag/run2_and30/build/` 下 4 个已登记 xlsx，避免解压后内置清单自检失败。
- **演示前端 v2（2026-12-19，含审计修复与 M3b）**：`rag/answer/i4_ui/` 为独立非基线演示副本；`static/index.html` 升级为人大红宣纸 / 学术暗夜双主题、问答 sticky 双栏工作台 + 动态 SVG 证据连线 + 本次核验摘要、四阶段真实遥测带、搜索 7:3 透视侧栏（子站分布筛选含占比条 / 年份柱状图）、`*.ruc.edu.cn` 子域中文映射（未命中直显 hostname）、15 组实体树消歧规则抽屉与标题/摘要关键词高亮；**v2.1 增量**：按方案 A 移除「全部演示样例」侧滑抽屉，改为首页搜索框下方内嵌 5 组功能标签演示区（`推荐演示 (4)` / `条件与流程 (4)` / `时效与历史 (3)` / `主动拒答 (3)` / `附件与搜索 (2)`，覆盖全部 14 条去重样例，零 `阶段一` / `demo.md` / `dev-xxx` 内部编号，零 `innerHTML`），保留右上「实体树消歧规则 (15 组)」轻抽屉，`SUBDOMAIN_DEPTS` 补 `v: '微人大'`；**Tier 1 + Tier 2-A/2-B 审计修复**：后端仅 `i4_ui/server.py` 修复附件解码/路径脱敏、`/page` 重定向白名单、缓存异常不落盘、裁判与解析容错、空内容重试及词法护栏，前端修复降级展示、SVG 连线滚动重绘/`hideLinkVisual`、区间合并高亮、OR 三态说明、`AbortController`+`requestSeq`、附件缓存失败回删、长条款展开、`unsupported_claim` 诊断折叠、年柱联合筛选、`hidden` 过滤与同题重复页折叠等；**仅 `/search` 新增带冲突/降权豁免的 M3b 标题词覆盖提权**（`weight=0.30`, `min_cov=0.60`, `min_terms=3`，仅非降权非空标题且 `len(used)>=3`，payload 增 `title_cov_rerank`；`/ask`、检索/生成/评测基线与 `rag/current` 零改动），离线 4 断言通过；**I7（离线 + 影子 L3）门禁结论：不开启，不新增代码或数据**；演示运行态经 `RAG_ENV_FILE=~/.config/rag_llm_demo.env` 将裁判热切 `deepseek-flash → gpt-6.3-astra`（`cross_provider`），离线报告 / PPT 第 4 页仍以 `deepseek-flash → deepseek-v4-pro` 封板结果为准；微人大 `v.ruc.edu.cn` 299 条中 295 条为 SSO 壳页，不爬登录态、不做增量补爬。零外网 CDN。SHA-256：`server.py` `7a83ba0a1b9897600b7e5b00b99cf7f480eeb9ed1ddafe4e32d7e4fa48782aea`（150,071 B / 3,388 行）、`static/index.html` `d73646cf986b7826b4038c6c2681e02386acb50ee42082e694893463089f35e1`（117,447 B / 2,713 行）、`i4_ui/MANIFEST.md` `6e011a422d40af8b31a478ac4e803b34d73124e8ced096ec08bf29cd8fcfc9ad`（28,212 B）、`i4_ui/SHA256SUMS` `4b823b5a8d728147285a6d67b25b106893f7d0a87ce27556bcd8590a16fcebc3`（551 B）；`i4_ui` 清单 7/7。
- **2026-12-19 晚二轮前端修复（仅 `static/index.html`，`server.py` 未动）**：`requestJson(path, timeoutMs, options)` 增加 `trackActive = options.trackActive !== false`，`initHealth()` 用 `{ trackActive: false }` 请求 `/health` 不再占用 `activeController`；成功/失败分支显式成对移除旧状态类；新增 `ensureHealthOnline()`，任一 `/search` 或 `/ask` 成功返回后自动重试 `/health` 恢复绿点，`#healthBox.err` 点击重试且 `cursor: pointer`；`SCENARIO_TABS` 的 `时效与历史` 首位新增「商学院 2027 MPAcc 简章」（`问答·最新`，组内 3 条为 最新→过期标→历史，5 组共 16 项 / 14 条去重样例）；`SUBDOMAIN_DEPTS` 补 `mpacc: '商学院 MPAcc'`；新增 `CORPUS_CUTOFF = '2026年10月23日'` 与 `hasFutureYear(q)`，`refuseReasonDetail(data, query)` 对 `time_sensitive` 及未来年 `generator_insufficient`/`no_evidence` 返回含截止日与跨期活动说明的拒答文案（`unsupported_claim` 原精细文案不变），`renderVerifySummary` 对 `answered` 且未来年追加「快照口径：语料截止 2026-10-23（跨期后续变动以官网为准）」提示且不拦截作答。最新哈希：`server.py` 仍 `7a83ba0a…`；`static/index.html` `d73646cf986b7826b4038c6c2681e02386acb50ee42082e694893463089f35e1`（117,447 B / 2,713 行）、`i4_ui/MANIFEST.md` `6e011a422d40af8b31a478ac4e803b34d73124e8ced096ec08bf29cd8fcfc9ad`（28,212 B）、`i4_ui/SHA256SUMS` `4b823b5a8d728147285a6d67b25b106893f7d0a87ce27556bcd8590a16fcebc3`（551 B）；`i4_ui` 清单 7/7。
- **2026-12-19 晚轻收尾（仅 `static/index.html` 与 `期末展示/提问备答_1分钟.md`）**：演示前端 `SCENARIO_TABS` 的 `时效与历史` 首位由商学院 2027 MPAcc 替换为已过 I1 实测必答的 `p2-014` 样例「数字人文 2026-09 活动时段」（`问答·最新`）；`SUBDOMAIN_DEPTS` 增 `dh: '数字人文研究中心'` 并保留 `mpacc: '商学院 MPAcc'`；红点自愈修复与 `CORPUS_CUTOFF`/`hasFutureYear` 逻辑未动。`期末展示/提问备答_1分钟.md` 仅在 Q6【追问补充】末尾追加静态快照与来源卡跳转/本地存档对照及外链多跳限制说明，Q6【25 秒首答】与其余内容零改动。最新哈希：`static/index.html` `33b443a748fa4dcae3d705a1960f26ffdef202ec1c74716181efdcbe5b62b309`（117,465 B / 2,713 行）、`i4_ui/MANIFEST.md` `e363ec04bb1bb5dc13bf811a3b13756e74f05c504adaf8cfb337c691d4714851`（29,143 B）、`i4_ui/SHA256SUMS` `55d78a0b3832dbb2ba87342dad777394e8f1e26420c92028d5097bfe54717c8d`（551 B）、`期末展示/提问备答_1分钟.md` `691f34c344d6e3ab8efb9464272bfd1ba37fd2d4b34444d7492f0703ddfb6fb6`（9,060 B）；`server.py` 仍 `7a83ba0a…`（150,071 B）。
- **清单口径**：`rag/` 74 份 642 条 + `search3/提交_20261124` 1 份 5 条 = **75 份 647 条**；2026-12-14 全仓实测 647/647 PASS、0 失败。
- **展示终稿（2026-12-16 Carbon 终审；最新 12-19 终版口径见下条）**：`期末展示/期末展示_增强校园搜索引擎_5页.pptx`（表格正文/表头 14pt、右侧卡片正文 14pt、7 条 bullet 正文 14pt、脚注 12.5pt、页脚 11.5pt；Slide 1 改“超语料零误答”，Slide 4 精简第 4 列/脚注/卡片括号说明，Slide 5 改“54.5 万索引外另有 52,774 条 C 类页”与“远超 500 ms 红线余量 244 ms”；SHA-256 `4ab3d70b8d6dd764e723498dcfbd9cfaebb0fce9b16d9f2e365705f7efc58534`）+  `讲稿_3分钟.md`（严格 534 音节：P1 117 / P2 100 / P3 87 / P4 113 / P5 117，约 2:49；P1 0:00–0:37，五页预算合计 2:49，留 11 秒缓冲）+ `提问备答_1分钟.md`（Q1–Q8，首答 + 追问两段式；Q3/Q4/Q5 首答 64/79/84 音节）。三件套 SHA-256：PPT `444dd839…`、讲稿 `2c9beae0…`、备答 `691f34c3…`。
- **2026-12-19 终版收口（PPT 第 3 页内嵌 30 秒实机演示视频 + 讲稿 P3 同步；历史 533 口径，最新 513 锁稿见下条）**：`期末展示/期末展示_增强校园搜索引擎_5页.pptx` 内嵌 `ppt/media/media1.mp4`（7,185,378 B，1920×1022 H.264 yuv420p 无音轨约 29.70 s），PPT 实测 8,124,396 B（约 7.75 MiB），SHA-256 `0664ad5710fe49b3a34c87723673802982aefe5be12d8e71b9369443965b5d8d`；`期末展示/讲稿_3分钟.md` 终版统计 533 音节（P1 117 / P2 100 / P3 86 / P4 113 / P5 117，约 2 分 48 秒 / 2:48.3），第 3 页标题与正文改为 30 秒实机演示口径、应急删减点改为 P3 删 15 音节，SHA-256 `95410d9288556f17cec3c24700642aa94925d2b518d4b500f705d29176ad2555`（2,976 B / 32 行）；`提问备答_1分钟.md` 仍 `691f34c3…`（9,060 B）。三件套合计 8,136,432 B（2026-12-19 实测）。
- **2026-12-19 最终锁稿（513 音节 / 舞台 2:39–2:49）**：`期末展示/讲稿_3分钟.md` 全文替换为 17 行最终锁稿，精确口播音节 513（P1 99 / P2 95 / P3 72 / P4 112 / P5 135）；P3 配 29.7 秒无声录屏，舞台实际 205 音节/分约 2 分 39 秒（留 21 秒缓冲）、190 音节/分约 2 分 49 秒（留 11 秒缓冲）；目标卡点 P1 0:00–0:30、P2 0:30–0:59、P3 0:59–1:29、P4 1:29–2:03、P5 2:03–2:45；页内应急删减 P4 过 2:00 省约 6 秒、P5 过 2:38 省约 7 秒。SHA-256 `671fca93796df3de2a8e75eaa479c8605f3e8857324840f9780782302412ddcf`（2,996 B / 17 行）；`提问备答_1分钟.md` 未动仍 `691f34c3…`（9,060 B）；PPT 未动仍 `0664ad57…`（8,124,396 B / 约 7.75 MiB）。三件套合计 8,136,452 B（2026-12-19 实测）。
- **2026-12-19 精简排版同步（讲稿与备答）**：`期末展示/讲稿_3分钟.md` 保持精简排版原文（19 行），SHA-256 `1065e5d2e99587739add1e48e61ae98eaedfa8071dd1de8ddd6002be15c4458d`（1,688 B）；`期末展示/提问备答_1分钟.md` 保持 `# Q&A` 表格精简版原文（15 行），SHA-256 `f897e9701c30c61aedfc5c2f87fff19cca234b0a49edb24e9a70a5954b443eb5`（9,197 B）；PPT 未动仍 `0664ad57…`（8,124,396 B / 约 7.75 MiB），三件套合计 8,135,281 B；两文件与更新后的 `rag/SUBMIT.md`、`交接_I阶段_入口.md` 已覆盖同步交付目录并双边 SHA-256 一致。
- **2026-12-19 6 页定稿（PPT 更名 + 讲稿按实测语速扩写 + 备答补 55.8% 日期覆盖）**：`期末展示/IsukaShinji_增强校园搜索引擎.pptx`（替代旧 5 页 `期末展示_增强校园搜索引擎_5页.pptx`；P1–P4 及第 3 页内嵌 `ppt/media/media1.mp4` 零改动，仅页码更新为 `02–04 / 06`；原 P5 拆分为 P5「跨厂商复验与 8 项策略负结果」与 P6「系统局限、演进方向与参考资料」），实测 8,065,415 B（7.69 MiB），SHA-256 `a0e4b61ee78222e5033d148db2f1b78525dd68a2d28b3ed7c515e842713700a6`；`期末展示/讲稿_3分钟.md`（6 页纯净版大白话，P1 点明“增强”两处，去掉“谢谢”），3,168 B，SHA-256 `c6b230085d727e39bcdfdb6c70a97f7e20fbb56c01b782a65462835ebed873c4`；`期末展示/提问备答_1分钟.md` 末尾补 1 行 55.8% 日期覆盖说明，9,648 B，SHA-256 `073c8372055f635ec8f7be7759ab732dc9de348650d7829b93f5aa9cc3e2b19c`；三件套合计 8,078,231 B。
- **交付目录与可选压缩命令**（2026-12-14：本次直接交付未压缩文件夹，不生成 `.tar.gz`；如后续需要压缩再执行下列命令）：
- **未压缩交付文件夹**：`/mnt/e/大学学习/大三/大三第一学期/week16_code`（按上列交付范围与排除项直接展开，与下方可选压缩包路径并列）。

```bash
cd "/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论"
OUT="/mnt/e/大学学习/大三/大三第一学期/week16_code.tar.gz"
tar -czf "$OUT" \
    --exclude='__pycache__' --exclude='*.pyc' --exclude='*.tmp' --exclude='*.part' \
    --exclude='*.bak_*' --exclude='*.sqlite' --exclude='*.env' --exclude='jieba.cache' \
    --exclude='work4' --exclude='.workbuddy' --exclude='.git' \
    rag 期末展示 工具/search3 交接_I阶段_入口.md AGENTS.md
ls -lh "$OUT"
```

- 实测干跑（2026-12-14）：压缩包约 50.5 MiB（52.96 MB，2026-12-14 干净解包复验实测）、1002 个文件 + 107 个目录 = 1109 个 tar 条目；包内含 74 份 `SHA256SUMS`（`rag/` 74，`search3/提交_20261124` 的 1 份不在包内，全仓合计 75 份）；解包后内置 74 份清单自检 0 失败。清单计数：`tar -tzf "$OUT" | grep -c '/SHA256SUMS$'`（实测应得 74）。
- 作业 4 单独上传：`work4/IsukaShinji.xlsx`（OBE 只需要这一个文件）。
- **2026-12-19 展示文件哈希补记**：`期末展示/提问备答_1分钟.md` 10,082 B，SHA-256 `fd1e5d129db5ff45b246d0704a233a66128d6b64097582b0b54fb1f41b0d44be`；`期末展示/IsukaShinji_增强校园搜索引擎.pptx` 8,065,437 B，SHA-256 `9ddc2a20e9797a85c00d1ca4c046a3232733ca2bacc6870982ad9642c45cae25`。
- **2026-12-29 全课程结项补记**：期末展示与未来课堂两项最终提交（`期末提交/大作业/`、`期末提交/搜索引擎/`）均已完成，作业 3 官方 157 题成绩已归档，冻结基线 `rag/current/`、`rag/g2/` 与全仓 74 份 `SHA256SUMS` 均未改动。
