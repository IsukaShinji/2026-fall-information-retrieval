# 校园信息检索 + 可核验 RAG 问答

> 运行入口：`bash rag/current/run.sh`（`rag/run.sh` 为同一入口的薄包装）；历史快照：`c0/c0_5/c1_0/d0/d1/e1/e2/f0/f1/g1/g2/h0/h0_5/h0_6/h1/h1_1/h1_2/h2/h2a/h2b/h3/h4/h5a–h5j/h6–h36`、`rag/answer/h37–h65`（只读归档，不再改动）。
>
> **阶段一已收口（2026-11-29）**：server `3d4a4461…`（VERSION `h51-20261128`）、静态页 `1faf72a2…`、current `7/7`。阶段一终态 dev `14/17`、MRR `0.5343`、answered `17/18`、support 1.0、时间 `10/10`、F0 `4/4`、demo `8/8`、实体 `6/6`。
>
> **I 阶段检索侧已收口（2026-11-29）**：I1 的 S1 122 词为唯一正收益，p2 answered `67→72`、over `13→7`、R@10 `72→74`、`/search` p95 `287.74→255.75 ms`；I2 神经精排受 CPU 算力边界限制，I3 可实施反事实净增 `≤+1`，均不实施。冻结三元组 server `3d4a4461…` / Q `850f5b4e…` / index `1faf72a2…`；入口 `交接_I阶段_入口.md`。**Q 已由 `fd9e535f…` 变为 `850f5b4e…`，current `7/7` 只证明文件未变，不再代表阶段一查询行为。**
>
> **交付演示（独立副本）**：`bash rag/answer/i4_ui/run_demo.sh`（8767）；检索与生成核心同 `rag/current`，仅新增附件直链、句级引用高亮与两段式真实进度。I5.1 邻段截断、I6.1/I6.2 离线重排均未合并；运行链路保持 I1。

中国人民大学校园网页的单机检索与问答：BM25 检索 → 段落排序 → LLM 生成 → 逐引用校验；证据不足拒答，模型故障降级到检索结果。

## 目录

```
rag/
  README.md  run.sh  eval.sh  EVIDENCE.md  demo.md  SUBMIT.md
  current/        唯一运行入口：server.py、static、MANIFEST
  c0/ c0_5/ c1_0/ 切块与排序试点（证据，不参与运行；c0_para.sqlite 留在运行区）
  d0/ d1/         /search 与 /ask 契约、报告、归档哈希
  e1/ e2/         评测指标、κ、失败分析
  f0/ f1/         Web UI、gold 清洗、prompt v2 失败实验记录
  g1/             G1 离线复算脚本与 eval_out/
  g2/             G2 成品验收、课程报告与证据
  h0/ h0_5/ h0_6/ 时间元数据抽样与残差审查（证据，不参与运行）
  h1/             全量时间 sidecar 的脚本、统计与归档说明（sqlite 留在运行区）
  h1_1/           sidecar 有效性与来源审计（只读，不重建）
  h1_2/           发布时间重选 v2（只读 candidates_json，不重扫 HTML）
  h2/ h2a/ h2b/   时间意图、相对降权与 sidecar 展示
  h3/ … h5j/      证据链修复、端到端、时间/性能/run 护栏
  h6/             8 条 demo 与报告数据卡
  h7/ h7_1–h7_3/  实体约束降权与边界修复
  h8/ h9/         dev-018 归因、候选池 50/100 A/B
  h10/ h11/ h11_1/ h11_2/  压测、启动预热与静态词表
  h12/ h13/       哈希口径收口、入口与验证空窗
  h14/ h15/ h16/  版本号、文档收口与数据卡
  h17/ h18/       来源链接在线优先、本地存档、sha1 信任边界
  h19/            query 对照、最终回归与收工
  h20/            非确定性重复实验（短 query + 完整 dev-001 各 5 次）
  h21/            23:36 日志溯源、MANIFEST 校正与 run.sh -B
  h22/            报告与文档补 H17–H21（G2 §11、数据卡、README/SUBMIT/交接）
  h23/            8766 降级核验、短 query 标题短语加权
  h24/            实体树（15 父单位 / 70 节点 / 103 词项）与归属分级降权
  h25/            list_page 参与实体树降权（系数减半）、文档收口
  h26–h36/        条件调参、鲁棒性/抽样、清单全覆盖与文档收口
  answer/         H37–H65、I0–I6、P0–P7 归因/AB/去重/验收/收口与 I 阶段报告补章；STOP.md、NEXT.md、p2_runtime/
```

## 数据位置（不在仓库内）

- doc 索引：`~/search3_work/full_index_v2/full_index_544615_simhash.sqlite`（544,615 行 / 2,001,960,960 B）
- 段落库：`~/search3_work/para_index_v1/para.sqlite`（535,052 篇 / 3,821,423 段 / 8,947,134,464 B）
- HTML：`~/search3_work/html/`（631,350 文件 / 26,745,344,332 B）
- 评测集：`~/search3_work/rag/eval/queries_dev.jsonl`、`queries_test.jsonl`（36 answerable + 12 拒答）

## 运行区契约

`server.py` 启动预检在导入查询模块前校验以下 6 条必须存在：

- `~/search3_work/logs/run_pilot_1000.py`
- `~/search3_work/logs/build_full_index_v2.py`
- `<repo>/工具/search3/query_full_index_v2.py`
- `~/search3_work/rag/c0_5/c0_5_eval.py`
- `~/search3_work/rag/c0/c0_eval.py`
- `~/search3_work/rag/c0/c0_build.py`

3 个只读库：`~/search3_work/full_index_v2/full_index_544615_simhash.sqlite`、`~/search3_work/para_index_v1/para.sqlite`、`~/search3_work/date_sidecar_v2/date.sqlite`。

布点命令（在仓库根目录执行）：

```bash
cp -p 工具/search3/run_pilot_1000.py ~/search3_work/logs/run_pilot_1000.py
cp -p 工具/search3/build_full_index_v2.py ~/search3_work/logs/build_full_index_v2.py
cp -p rag/answer/p2_runtime/c0_5_eval.py ~/search3_work/rag/c0_5/c0_5_eval.py
cp -p rag/answer/p2_runtime/c0_eval.py ~/search3_work/rag/c0/c0_eval.py
cp -p rag/answer/p2_runtime/c0_build.py ~/search3_work/rag/c0/c0_build.py
```

`query_full_index_v2.py` 由 `TOOL_DIR` 直接从仓库读取，不执行 cp；`PROJECT` 按 `RAG_PROJECT_ROOT` → `server.py` 逐级父目录 → `cwd` 逐级父目录 → 旧仓库路径依次探测，取首个存在 `工具/search3/query_full_index_v2.py` 的目录作为仓库根。`TOOL_DIR` 指向该仓库，改 `工具/search3/query_full_index_v2.py` 会同时改变运行行为（Q 的治理口径）。

## 起服务（三条命令）

```bash
bash rag/current/run.sh
curl -s http://127.0.0.1:8765/health
# 浏览器打开 http://127.0.0.1:8765/
```

`current/run.sh` 自动 source `~/.config/rag_llm.env`；缺 `RAG_LLM_API_KEY/BASE_URL/MODEL` 时打印清晰告警并以**离线模式**启动（`/health` 与 `/search` 正常 200，调用 `/ask` 返回 200 `status=degraded` / `reason=llm_not_configured` 与候选证据；配置 key 后启用 `/ask`）；缺 doc/para 库退出 3，缺 date sidecar 退出 4，`--port` 透传；`rag/run.sh` 只做 `exec bash rag/current/run.sh "$@"`，不再指向 f1。

- `rag/current/run.sh` 默认执行 `~/search3_work/rag/app/server.py`（`SERVER=` 行，`RAG_SERVER` 可覆盖）。
- 直接跑仓库代码：`RAG_SERVER=$PWD/rag/current/server.py bash rag/current/run.sh --port 8765`。
- 或同步布点四个文件到 `~/search3_work/rag/app/`：`server.py`、`entity_tree.json`、`warmup_terms.txt`、`static/index.html`；校验：`sha256sum ~/search3_work/rag/app/server.py rag/current/server.py` 必须同值。

现场演示副本：

```bash
bash rag/answer/i4_ui/run_demo.sh
# 浏览器打开脚本打印的 http://127.0.0.1:8767/
```

## 来源链接与本地存档

- `/page?sha1=`：从 doc 表取规范 URL；仅 `ruc.edu.cn`/子域探测在线，2xx/3xx 跳原站，失败跳 `/archive?sha1=`；`url` 参数不参与跳转。
- `/archive?sha1=`：para 正文单页；无段落文档回退 doc，显示标题、原 URL、发布日期与“该页原站无可提取正文”。
- 命令：`curl -s -o /dev/null -w '%{http_code} %{redirect_url}\n' 'http://127.0.0.1:8765/page?sha1=01ac9e54030043d3d56ab9ef8685b70383fa01d5'`；`curl -s 'http://127.0.0.1:8765/archive?sha1=c3d81c82e0356104cce732c1b1ef5ce25fb25df3' | grep -c '该页原站无可提取正文'`。

## 复验

```bash
bash rag/eval.sh
```

纯离线：doc 级 dev/2025、段落级三分母、E1b/E2a 从既有 answers JSONL 重算；输出 `rag/g1/eval_out/summary.json`。全绿为 `status=OK`；任一差异 >1e-6 报 `MISMATCH` 并以非零退出。

## 产物索引

每个数字的源文件与复现命令见 `rag/EVIDENCE.md`；演示脚本见 `rag/demo.md`；I4–I6 汇总见 `rag/answer/i4_i6_summary.md`；P4–P7 见 `rag/answer/p4_citation_layers.*`、`p6_doc_prior_ab_report.md`、`p7_significance.*`；I 阶段报告补章见 `rag/answer/报告_I阶段补章.md`；提交清单与体积见 `rag/SUBMIT.md`。

## 已知限制

- test 指标（11/18）属 prompt **v1**；v2 已撤回（`failed_experiment`），不得作为改进引用。
- C 类 52,774 页无正文；PDF 附件未解析；覆盖缺口见 EVIDENCE 与 e2a 报告。
- 17/18 条 dev 只是方向判断；D 板块硬门为 `hit_any@5 ≥ 14/17` 且 `doc recall@50 ≥ 17/18`。
- 时间 sidecar v2 已建（544,615 行；valid 304,073/55.83%、高置信选中 290,096/53.27%、无日期 240,532/44.17%、suspect_future 10；候选级 high 296,030/54.36% 仅作候选统计）；H2 已只读接入 `/search` 与 `/ask` 并做时间意图相对降权（`TIME_FACTOR=0.8`，时间降权仍豁免 `list_page`/无日期/`suspect_future`），H2b 增加 explicit 标题年份优先；dev doc17 `14/17`、MRR `0.5343`；10 条 suspect_future（libproxy 6）不作正常日期，可信上界 2026-10-23；缺失日期仍回退 max-year。
- H24–H26 实体树对 ≤16 字短 query 另做归属降权：content_page `exact 1.0 / 同院 0.75 / 其他 0.6 / 无单位 0.65`；list_page `1.0 / 0.85 / 0.75 / 0.8`；与时间、短语、实体因子连乘。H26 已核实 H25 top-5 第 2–4 名为无关文献后调参。
- H27–H30：显式 AND/OR 只读实验无上线收益；judge 画像定位 30 s 尾部；H29 多 root 实体树豁免；H30 生成保留 1 次重试、judge 固定 0 次，attempt 写入响应与访问日志。
- H31：H30 报告与 retry JSON 对齐；h30/h26 demo 标题修正；20 条输入鲁棒性测试全有终态，无 5xx、无崩溃，纯符号 400 仅限规定集合。
- H32：固定种子 `20261127` 分层抽 50 条；五类各 10 条；50/50 搜索 200、各 5 条，top-1 overlap `32/9/9`，异常 9 条；超语料拒答率 `10/10`。
- H33：list_page 时间降权 `0.9`（content `0.8`）；空标题在 `/search` 与 `/ask` 后置并标“无标题”；H32-021/035 改善。
- H34：page_class 增加平均段长 `avg_len=total/count`，`<80` 判 `list_page`；诊断早退清零；H32-008 均值 `171.2` 未被改判，验收失败原样保留。
- H37–H41：H38-A 复核生成缺口为 query 级 `4/8=50.0%`；prompt 加长无收益；分号误杀已修；H41 镜像去重 `18→0`、answered `16/18`、support `49/49=1.0`；当前 server `3d436cd1…`（VERSION `h41-20261128`）、静态页 `31ece41c…`；H38-C3 哈希沿革 `b048f3fb…`。剩余为评测粒度与语料边界，当前停手见 `rag/answer/STOP.md`。
- H42 同哈希证据：server `3d436cd1…`、support `57/57=1.0`（H43 实测）、demo `8/8`、镜像去重 `18→0`；`h42_demo.json` 不覆盖 H6 历史。
- H48/H49：来源卡按答案引用分区、未引用折叠；同文档多段标注；仅改前端，server `c09308d1…`、index `1faf72a2…`。
- H50：最终哈希全套验收 13 项，实体 `5/6`、dev answered `15/18` 两项低于基线；详见 `rag/answer/h50_report.md`。
- H51/H52：冲突文档短语 factor 封顶 1.0；h7_3 离线补 phrase/tree；judge 超时 45s；`/ask` 前端 `115s`；实体 `6/6`、dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、answered `16/18`；demo `8/8` 见 `rag/answer/h51_demo/`；server `efdfbb58…`、VERSION `h51-20261128`；H54/H55 补 OR 提示与 `/search` `semantics` 字段。
- H58：`/ask` 邻段扩展，dev-004 `refused→answered`（claims 4、support 4/4）、dev-011 claims 6/support 6/6；dev 检索 `14/17`、MRR `0.5343`。
- H59：`/search` 完全同文去重（simhash 相同 + 正文 Jaccard `≥0.95`），grs/gs 单条、50 候选移除 6、输出仍 10；F0 `4/4`。
- H60：`rag/demo.md` 第 7 条改为 answered；G2 dev-004 同步为邻段扩展后作答。
- H61：server `efdfbb58…`、index `1faf72a2…`；最终验收 answered `16/18`、时间 `10/10`、F0 `4/4`、demo `8/8` 差异 0、实体 `6/6`；总表见 `rag/answer/h61_report.md`。
- 归档：清单数量与逐文件校验结果统一见 `rag/EVIDENCE.md`。
- 运行副产物：`rag/run2_and30/smoke/` 与 `rag/g1/eval_out_skip_e2a/` 的 `SHA256SUMS.runtime` 不计入交付清单。

- H62/H63（2026-11-29）：server `3d4a4461…`；`/ask` 邻段上限 `500`；answered `17/18`、support 1.0（62–63 claims，随生成波动）、`/search` 30 轮 p95 `287.74 ms`；H63 coverage 复跑 `judge_covered=22/51`、demo `8/8`。
- I4 交付层只存在于 `rag/answer/i4_ui/`：I4.1 附件端点、I4.2 句级高亮、I4.3 两段进度、I4.4 附件卡、I4.5 演示脚本均通过；不改 `rag/current`，副本不是交付基线。
- I5.1 邻段句末延伸不合并（23 条 answered `22/23`、support `1.0` 不变）；I6.1 稀有词覆盖四档全部破门，I6.2 AND 补池使 L0 R@10 `74→71`、dev any `14→13`，均不合并。
- 无引用约束对照（p2 100 条）：answered `72→76`、over `7→4`、term all80 `64/109→72/109`、judge all80 `70/109→82/109`；但超语料拒答 `20/20→19/20`、under_refusal `1`。A/B support 分母不同，不能直接相减。
- E2a 六条 test 误拒仅对 2026-11-21 存档做只读归因：3 条文档未召回、3 条段落/生成器不足；未读 test 原题、未重跑。跨厂商 κ 已于 2026-12-12 用三家独立厂商跑完 900 条校准版（见 `rag/answer/kappa_cross_models_report.md`；D 真负例假阳性 `6.5%–12.8%`、基线 `6/47=12.8%`；分任务模型间 κ：A `0.578–0.847` / B `0.686–0.930` / C `0.834–1.000` / D `0.792–0.835`）。
- P0（运行区源码归档）：`rag/answer/p2_runtime/` 收 `c0_5_eval.py`、`c0_eval.py`、`c0_build.py` 与两份 logs 脚本（哈希一致的不重复备份）；`rag/README.md` 运行区契约列 server.py 校验的 6 条路径与 3 个只读库；sha256 见 `rag/answer/p2_runtime_report.md`。
- P4（引用两层）：段落精确 `53/80`（answered `53/72`）、文档级 `61/80`（`58/72`）；8 条差额为邻段扩展口径，非机制缺陷；key_point `80/80` 饱和仅作脚注；见 `rag/answer/p4_citation_layers.*`。
- P5（演示副本文案）：`i4_ui` 的 PR 徽章标“不参与排序”、页脚注明日期仅时间类查询降权；`rag/answer/i4_ui/SHA256SUMS` 7/7。
- P6（DOC_W 结构假设）：`DOC_W=1.0` 诊断 + 4 变体离线回放，dev 均降至 `13/17`（B0 `14/17`），`citation` 未过 `56/80`，gate=False，永久关闭；见 `rag/answer/p6_doc_prior_ab_report.md`。
- P7（显著性）：I0→I1 七个端点精确双侧 McNemar + 6 项 Wilson 95% CI；仅 over_refusal `p=0.03125`，7 端点 Bonferroni `0.05/7=0.007143` 下无显著，定性为方向性改进；见 `rag/answer/p7_significance.*`。
- I 阶段报告补章：`rag/answer/报告_I阶段补章.md`（I.1–I.5，口径分列、逐数可追溯）。
