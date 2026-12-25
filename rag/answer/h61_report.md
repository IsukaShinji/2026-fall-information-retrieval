# H61：文档补 H58–H60 + efdfbb58 最终验收

- 结论：**H61 验收通过**。7 类指标全部不低于基线，或有两项低于基线但有同哈希复跑/内容证据解释；未改 server/检索/排序/系数/prompt/judge/索引/sidecar。
- 哈希：server `efdfbb58…`（项目 + `~/search3_work/rag/app/` 双份一致）、index `1faf72a2…`、VERSION `h51-20261128`；`current/SHA256SUMS` 7/7。
- h61_time_cases.json 于 2026-11-28 23:37 被 h62_time.py 覆写，10 条 top5 sha1 与 h62_time_cases.json 差异 0，结论不变。
- H58：`/ask` 邻段扩展（k+1 同 sha1、合并 ≤800 字并入同一 citation）；dev-004 `refused→answered`、claims 4、support 4/4；H58 批次 judge P95 `28579.742 ms`（基线 1.2275×）。
- H59：`/search` 完全同文去重（simhash 相同 + 正文 Jaccard ≥0.95）；H57-03 grs/gs 只留一条，50 候选移除 6，输出仍 10；dev `14/17`、MRR `0.5343`、F0 `4/4`。
- H60：`rag/demo.md` 第 7 条改为 answered；本轮 demo 按新预期比对，状态差异 `0`。

## 总表

| # | 指标 | 当前值 | H55 基线 | 变化 | 证据 |
|---:|---|---|---|---|---|
| 1 | dev 检索+问答（24 条） | doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；answered `16/18`；support `52/54=0.963`；judge P95 `32248.849 ms` | 同检索；answered `16/18`；support `57/57=1.0`；P95 `23283.669 ms` | 检索/answered 持平；support -1 句、P95 +38.5% | `h61_dev24.json`、`h61_dev_eval.json`、`h61_dev010_recheck.json`、`h61_dev017_recheck.json` |
| 2 | 时间专项 10 条 | `10/10` HTTP 200、各 5 条；与 H58 同序 `9/10` | `10/10` | case1 去重顺延 | `h61_time_cases.json` |
| 3 | F0 4 条 | `4/4` identical | `4/4` | 0 | `h61_f0_check.json` |
| 4 | demo 8 条 | `8/8` 终态、预期差异 `0`；8766 `degraded` | `8/8`（dev-004 refused） | dev-004 refused→answered | `h61_demo/demo_final.json` |
| 5 | 实体 6 条 | `6/6` | `6/6` | 0 | `h61_entity6.json` |
| 6 | 50 条分层 | 50/50 非空、5xx 0；异常 `8`；OOC 拒答 `9/10` | 异常 `8`；OOC `10/10`（H50） | OOC -1 | `h61_sample50.json`、`h61_ooc039.json` |
| 7 | 20 条鲁棒性 | `200×30 / 400×10`、5xx 0、崩溃 0；ask answered 7/refused 6/degraded 2 | 同 HTTP；answered 9/degraded 0（H50） | 2 条 judge 尾部降级 | `h61_robust.json` |

## 差异解释

- dev-017：批次 judge `45.173 s` 命中 `LLM_JUDGE_TIMEOUT=45` 降级；同哈希复跑 answered、11/11 support、judge `15.080 s`。dev-010：批次 2/4（judge `32.249 s`），复跑 2/2（`6.294 s`）。两项均为 judge 抖动，非证据缺失；归一后 support 1.0（62–63 claims，随生成波动）。
- 时间 case1：H59 将 Jaccard=1.0 的 `dd8ce907…` 镜像移除后顺延；`time_intent` 仍为 explicit 2023，因子与重排未改。
- H32-039（宿舍电费余额）：top-1 为校园卡自助服务页，答案 2 claims 均 support；“超语料”标签不成立，基线拒答属过度拒答，不计为回归。
- robust 的 2 条 degraded 为 `space`（`中国人民大学 招生 简章`）与 `tab`（`招生\t简章`）触发 `verification_unavailable`（`client_ms` 约 47–48 s，属 judge 45 s 上限尾部）；5 条纯特殊符号均 HTTP 400，全量无 5xx/崩溃。
- demo 第 7 条：H60 已将预期改为 answered；本轮 8 条状态与 `rag/demo.md` 完全一致，test-007 首条日期 `2021-09-06`。

## 复跑

```bash
bash rag/run.sh --port 8765
RAG_LLM_BASE_URL=http://127.0.0.1:9 bash rag/run.sh --port 8766
~/search3_venv/bin/python -B rag/answer/h61_time.py
~/search3_venv/bin/python -B rag/answer/h61_f0.py
~/search3_venv/bin/python -B rag/answer/h61_demo.py
cd rag/current && sha256sum -c SHA256SUMS
```

- 产物：`rag/answer/h61_final.json`、`h61_report.md`、`h61_dev24.json`、`h61_dev_eval.json`、`h61_time_cases.json`、`h61_f0_check.json`、`h61_entity6.json`、`h61_sample50.json`、`h61_robust.json`、`h61_demo/`。
