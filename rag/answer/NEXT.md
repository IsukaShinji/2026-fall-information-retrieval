# NEXT：I 阶段已收口（2026-11-29）

- **状态**：I0–I3 已收口，无待执行的低成本检索机制。冻结三元组 server `3d4a4461…` / Q `850f5b4e…` / index `1faf72a2…`；current `7/7`；8765/8766 无监听。
- **I0**：100 条评测集（80 可答 + 20 超语料，五类各 20），SHA `a759ec2d…`；三层基线见 `i0_baseline_report.md`。
- **I1**：S1 122 词，dev `14/17`、`11/17`、MRR `0.544118`；p2 answered `72/80`、over `7`、degraded `1`、support `0.994286`、citation `53/80`、`/search` p95 `255.75 ms`；dev `/ask` 复验 `17/18`、support `55/55=1.0`、degraded `0`。
- **I2**：CPU 算力与可兑现上限共同否掉神经精排，不实施；`T1∩T0=14/17` 不是 `/ask` 可引用。
- **I3**：全部可实施反事实净增 `≤+1`（`53→54`），未过 `≥3` 门；C3 依赖单域、控制组净 `0`。
- **I4**：I4.1–I4.5 全部通过，但只落在独立演示副本 `rag/answer/i4_ui/`（8767）；附件直链、句级高亮、两段式进度、附件卡、`run_demo.sh`。检索/生成核心同 current，副本不是交付基线。
- **I5/I6**：I5.1 邻段截断不合并；I6.1 稀有词四档全破门；I6.2 AND 补池 L0 R@10 `74→71`、dev any `14→13`；均不合并。
- **答辩补充**：无引用对照 answered `72→76`、over `7→4`，但超语料拒答 `20/20→19/20`、under `1`；E2a 六条误拒为早期 `9fb32d8c…` 存档归因（3 文档未召回 + 3 段落/生成器不足）；跨厂商 κ 于 2026-12-12 由 3 家独立厂商完成 900 条复验（`kappa_cross_models_report.md` 校准版；D 真负例假阳性 `6.5%–12.8%`、基线 `6/47=12.8%`；分任务模型间 κ：A `0.578–0.847` / B `0.686–0.930` / C `0.834–1.000` / D `0.792–0.835`）。
- **入口/汇总**：`交接_I阶段_入口.md`、`rag/answer/i_stage_summary.md`、`rag/answer/i4_i6_summary.md`、`rag/EVIDENCE.md`。
- **结论**：检索侧已无低成本杠杆；I4 仅作演示交付，不要再按下方历史 NEXT 开工。

---

# 历史：H61 收口（仅留档）
- 状态：H41 镜像去重生效，同文重复对 `18→0`、answered `16/18`、support `49/49=1.0`；H42 S1 修正去重补足循环的提前退出，最终回归见 `rag/answer/h42_report.md`。
- 版本：VERSION `h41-20261128`，server 哈希 `3d436cd1…`、静态页 `31ece41c…`，项目与运行副本一致；H38-C3 哈希沿革 `b048f3fb…`。
- 证据：`rag/answer/h41_dedupe.json`、`rag/answer/h41_report.md`、`rag/answer/h42_report.md`。
- H43/H44：`3d436cd1…` 同哈希复跑 support `57/57=1.0`、demo `8/8`、去重 `18→0`；g1 解绑顶层文档后自身 `10/10`。
- 边界：dev-017 的生成波动仍可能让未写事实被判 unsupported；不改 prompt。
- 复跑：起 8765 后 `set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python -B rag/answer/h41_dedupe.py`。

## H47-B0 影响面
- 只读模拟解除实体树 16 字限制：18 条 dev 中 6 条命中单 root、0 条 multi-root；可见 top-5 仅 dev-001 重排，gold 误降 0，top-5 变化 1 条。
- 判定可做；生产 `server.py` 未改。证据见 `rag/answer/h47b0_sim.json`、`rag/answer/h47b0_report.md`。
- 复跑：`~/search3_venv/bin/python -B rag/answer/h47b0_sim.py`。

## H47-B 已实施
- `/search` 实体树上限 16→60 字；`/ask` 显式保留 16 字；系数与 multi-root 豁免不变。
- dev-001 新闻通知 #3→#5，gold #1、factor 1.0；其余 17 条 top-5 不变。
- 回归：dev `14/17`、MRR `0.5343`、F0 `4/4`、demo `8/8`；server `52607305…`、current `7/7`。
- 证据：`rag/answer/h47b_case.json`、`rag/answer/h47b_dev.json`、`rag/answer/h47b_report.md`。

## H47-B2 `/ask` 放宽只读模拟
- 34 条（dev 18 + 时间 10 + 实体 6）模拟 16→60 字：eligible 11 条、multi-root 0；gold 误降 0、时间 top-1 变化 0、dev/实体 top-5 变化 0。
- 判定可放宽 `/ask` 到 60 字；但 `/ask` 文档因子对段落等比例缩放，dev-001 第 5 条仍是新闻学院，放宽不解决截图问题。
- 生产 `server.py` 未改，哈希仍 `52607305…`。证据：`rag/answer/h47b2_sim.json`、`rag/answer/h47b2_report.md`。
- 复跑：`~/search3_venv/bin/python -B rag/answer/h47b2_sim.py`。

## H47-B3 `/ask` 放宽与分数链
- `/ask` 实体树上限 `16→60`；`e2501a34` 因子 `0.6` 已乘入，段落 `0.885821→0.531493`，仍在 citation 第 5；第 6 段 `0.529196`，差 `0.002297`。
- 判定：不是因子传递缺失，接受“BM25 高、降权后仍第 5”，不调系数。
- 回归：dev `14/17`、MRR `0.5343`、时间 10/10 与 H47-B 同序、F0 `4/4`、新代码 demo `8/8`；server `c09308d1…`，current `7/7`。
- 证据：`rag/answer/h47b3_chain.json`、`rag/answer/h47b3_report.md`；复跑：`~/search3_venv/bin/python -B rag/answer/h47b3_chain.py`。

## H51 短语/实体互斥与 judge 45s
- server `efdfbb58…`（VERSION `h51-20261128`）、index `1faf72a2…`（`/ask` 115s）；项目与运行副本一致；demo `8/8` 见 `rag/answer/h61_demo/`（H60 新预期）。
- 冲突文档 phrase factor 封顶 `1.0`；h7_3 离线补 phrase/tree；judge `LLM_JUDGE_TIMEOUT=45`、`retries=0`，生成仍 `retries=1`。
- H54/H55：OR 提示、无日期不猜年份、拒答记忆已上线；`/search` 回传 `semantics`，OR/AND 分支实测通过。
- 实体 `6/6`、dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、answered `16/18`、support `1.0`、judge P95 `23283.669 ms`。
- H50 的 answered `15/18` 为 judge 30s 尾部；H51 修复后复跑 `16/18`。证据：`rag/answer/h51_report.md`、`h51_entity6.json`、`h51_dev18.json`。

## H58–H61 收口
- H58 邻段扩展：dev-004 `refused→answered`、claims 4、support 4/4、term `1/3`；dev-011 claims 6、support 6/6；证据 `rag/answer/h58_report.md`、`h58_adjacent.json`。
- H59 完全同文去重：`/search` 仅去 simhash 相同且 Jaccard `≥0.95` 的镜像；H57-03 grs/gs 单条、50 候选移除 6、输出仍 10；dev `14/17`、MRR `0.5343`、F0 `4/4`；证据 `h59_report.md`、`h59_mirror.json`。
- H60：`rag/demo.md` 第 7 条改 answered；G2 dev-004 同步为“邻段扩展后作答，覆盖 1/3 要点”。
- H61：server `efdfbb58…`、index `1faf72a2…`；dev `14/17`、MRR `0.5343`、answered `16/18`；时间 `10/10`、F0 `4/4`、demo `8/8` 差异 0、实体 `6/6`；批次 support `52/54`，同哈希复跑 dev-010 `2/2`、dev-017 `11/11`（归一 support 1.0（62–63 claims，随生成波动））；总表 `rag/answer/h61_report.md`、`h61_final.json`。
- 复跑：`bash rag/run.sh --port 8765`；`~/search3_venv/bin/python -B rag/answer/h61_time.py`；`~/search3_venv/bin/python -B rag/answer/h61_f0.py`；`~/search3_venv/bin/python -B rag/answer/h61_demo.py`。

- H62/H63（2026-11-29）：server `3d4a4461…`；`/ask` 邻段上限 `500`；answered `17/18`、support 1.0（62–63 claims，随生成波动）、`/search` 30 轮 p95 `287.74 ms`；H63 coverage 复跑 `judge_covered=22/51`、demo `8/8`。

- P6（2026-12-03）：`DOC_W` 四变体 dev 均 `13/17`，gate=False，永久关闭（`p6_doc_prior_ab_report.md`）。
- P7（2026-12-03）：七端点 McNemar 仅 `over_refusal` `p=0.03125`，Bonferroni `0.007143` 无显著；补章 `rag/answer/报告_I阶段补章.md` 为 I 阶段唯一叙述入口。
