# H50：最终哈希全套验收总表

**结论：最终验收未通过。** 实体用例 `5/6`（基线 `6/6`）、dev 可答 `answered 15/18`（基线 `16/18`），两项低于基线；其余 11 项不低于基线。

| 类别 | 指标 | 当前值 | 基线值 | 变化 | 状态 | 证据路径 | 备注 |
|---|---|---:|---:|---:|---|---|---|
| dev 检索 | hit_any@5（doc17） | 14/17 | 14/17 | 0 | 通过 | `rag/answer/h50_dev_eval.json` | 17 条有 gold 的 dev |
| dev 检索 | hit_all@5（doc17） | 11/17 | 11/17 | 0 | 通过 | `rag/answer/h50_dev_eval.json` |  |
| dev 检索 | MRR（doc17） | 0.5343 | 0.5343 | +0.0000 | 通过 | `rag/answer/h50_dev_eval.json` |  |
| 时间专项 | 10 条 top-5 与 H47-B/H34 一致 | 10/10 | 10/10 | 0 | 通过 | `rag/answer/h50_time_cases.json` | h11_2 自带 H5E 旧基线比较为 false，属既有基线差异；此处用 H47-B/H34 同序口径 |
| F0 | 冻结四题逐项一致 | 4/4 | 4/4 | 0 | 通过 | `rag/answer/h50_f0_check.json` | dev-001,dev-006,dev-008,dev-024 |
| 实体用例 | 6 条 top-1 无冲突 | 5/6 | 6/6 | -1 | <span style="color:#b42318">**失败**</span> | `rag/answer/h50_entity6.json` | 最新英语口译培养方案：ask top-1 为“2017级攻读英语笔译专业培养方案”，冲突=true；其余 5 条通过 |
| demo | 8 条终态与预期 | 8/8 | 8/8 | 0 | 通过 | `rag/answer/h50_demo/demo_final.json` | 8766 degraded；状态差异 0 |
| 50 条分层 | 异常数（top-1 overlap=no，越低越好） | 8 | 9 | -1 | 通过 | `rag/answer/h50_sample50.json` | OOC 拒答 10/10；5xx 0 |
| 20 条鲁棒性 | 200/400 与终态 | 200:30 / 400:10 | 200:30 / 400:10 | 0 | 通过 | `rag/answer/h50_robust.json` | 5xx 0；crashed 0；bad_400 0 |
| 答题 | dev 18 可答 answered | 15/18 | 16/18 | -1 | <span style="color:#b42318">**失败**</span> | `rag/answer/h50_dev18.json` | 分布：answered 15 / refused 2 / degraded 1；dev-001 verification_unavailable，judge 30158.938ms |
| 答题 | support 率 | 1.0000 | 1.0000 | +0.0000 | 通过 | `rag/answer/h50_dev18.json` | support 52/52 |
| 答题 | claims P95（answered） | 8 | 7 | +1 | 通过 | `rag/answer/h50_dev18.json` | 总 claims 47 vs 41，1.5x 门槛内 |
| 答题 | judge P95（ms） | 20470.483 | 21478.037 | -1007.554 | 通过 | `rag/answer/h50_dev18.json` | max 20470.483ms |

## 失败差异

- **6 条 top-1 无冲突**：当前 `5/6`，基线 `6/6`。最新英语口译培养方案：ask top-1 为“2017级攻读英语笔译专业培养方案”，冲突=true；其余 5 条通过。
- **dev 18 可答 answered**：当前 `15/18`，基线 `16/18`。分布：answered 15 / refused 2 / degraded 1；dev-001 verification_unavailable，judge 30158.938ms。

## 答题分布

- dev 18 可答：`answered 15` / `refused 2` / `degraded 1`；6 条应拒答全部 `refused`。
- `dev-001` 本次 `verification_unavailable`，judge `30158.938 ms`；demo 同题另一请求为 `answered`，属于 judge 30s 尾部波动。
- support `52/52=1.0`；claims 总数 `47`、P95 `8`；judge P50 `5040.389 ms`、P95 `20470.483 ms`、max `20470.483 ms`。

## 版本与哈希

- server 双份：`c09308d1003a537f566e0bd65f52c58f0db07ae663c6994ad623b7ad6224a30c`（项目 / 运行副本一致）。
- index 双份：`f2e1246d31321c1a6ec915e39da7586a0479797eb22ee795a59bd41aa019ab59`（项目 / 运行副本一致）。
- VERSION `h41-20261128`；`rag/current/SHA256SUMS` `7/7 OK`。
- doc 库 mtime：`2026-11-14 19:47:11.260843071 +0800`。
- para 库 mtime：`2026-11-20 23:10:13.924123412 +0800`。
- date 库 mtime：`2026-11-24 13:43:49.478482889 +0800`。
- 未改 server/检索/prompt/judge/索引/sidecar；current 清单不变。

## 复跑命令

```bash
~/search3_venv/bin/python -B rag/h7_3/h7_3_dev_eval.py --out rag/answer/h50_dev_eval.json
~/search3_venv/bin/python -B rag/h7_3/h7_3_cases.py
~/search3_venv/bin/python -B rag/h32/h32_sample50.py
~/search3_venv/bin/python -B rag/h31/h31_robust.py
~/search3_venv/bin/python -B rag/h13/h13_demo8.py
```

## H51 复核说明
- H50 的 `answered 15/18` 为 judge 30s 尾部随机命中：`dev-001` verification_unavailable（judge 30158.938 ms）。同哈希 `c09308d1…` 追加 3 次 dev-001 均为 `answered`，不是稳定回归；H51 已将 judge 超时改为 45s。

