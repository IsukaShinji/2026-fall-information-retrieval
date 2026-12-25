# H47-B3：/ask 放宽到 60 字 + e2501a34 分数链

## 结论

- `/ask` 实体树门槛已由 16 字放宽到 60 字，与 `/search` 一致；系数、multi-root 豁免、排序公式未改。
- `e2501a34` 的段落因子**已乘入**：0.885821 × 0.6 = 0.531493，算术校验通过；不是因子传递缺失。
- 降权后该段仍在 citation 第 5；第 6 条最终段仅低 0.002297，属于“原 BM25 高，降权后仍第 5”，接受并记录，不调系数。
- 回归：dev doc17 `14/17`、MRR `0.5343`；时间专项 10/10 与 H47-B 同序；F0 `4/4`；新代码 demo（8775/8776）`8/8`、状态差异 0。

## 改动

- `rag/current/server.py`：`ENTITY_TREE_ASK_MAX_QUERY_CHARS` `16 → 60`；同步 docstring。仅常量与注释，无排序/系数/正则改动。
- 新哈希 `c09308d1003a537f566e0bd65f52c58f0db07ae663c6994ad623b7ad6224a30c`；`rag/current/SHA256SUMS` 7/7 OK；运行副本同哈希。

## 文档级分数链（top-50）

| 项 | 值 |
|---|---|
| sha1 | `e2501a34072a017b4e7889afa1e9b30d5843d229` |
| title | 通知公告 _中国人民大学新闻学院 |
| 原始 BM25 排名 | 3 / 50 |
| 文档 BM25（越低越好） | -29.190659 |
| 实体因子 | 0.6 |
| 乘后 BM25（bm25×factor） | -17.514395 |
| 乘后排名（utility=-bm25×factor） | 5 / 50 |
| 第 6 名文档 | `a862b8fcb9…` 著名相声表演艺术家李国盛来我院作讲座-中国人民大学艺术学院 |
| 第 6 名文档 BM25 / factor / 乘后 | -20.510958 / 0.85 / -17.434314 |
| 与第 6 名文档分差（utility） | 0.080081 |

## 段落分数链（para_id 2752882）

| 阶段 | 分数 | 阶段排名 |
|---|---:|---:|
| answer_type 后（因子前） | 0.885821138 | 27 |
| 时间重排后 | 0.885821138 | 27 |
| 短语重排后 | 0.885821138 | 27 |
| 实体树乘因子后 | 0.531492683 | 19 |
| 实体冲突后（最终） | 0.531492683 | 19 |

- 因子：`0.6`；因子前 `0.885821138` → 因子后 `0.531492683`。
- `factor_arithmetic_ok = true`；是否乘因子：`true`。
- citation 位置：`5` / 5。
- 第 6 条最终段：para_id `604803`、sha1 `e9d652e8e3…`、title `中国人民大学新闻学院`、final `0.529196118`；与目标段差 `-0.002296565`。
- 说明：第 6 条最终段与“第 6 名文档”不是同一对象；前者按段落最终分，后者按文档乘后 BM25。两者均显示目标只以极小差距守住第 5。

## 回归与验收

- dev：hit_any `14/17`、hit_all `11/17`、MRR `0.5343`；门槛通过。
- 时间专项：10 条全部产出；ask top-5 与 H47-B `10/10` 同序、search top-5 与 H47-B `10/10` 同序（`ask_same=true`、`search_same=true`）。
- 说明：`h11_2_regress` 自带的 H5E 旧基线比较仍为 false，这是 H33/H41 之后的既有基线差异；本轮未改 `/search` 与时间逻辑。
- F0：`4/4` 一致（`dev-001,dev-006,dev-008,dev-024`）。
- demo：新代码 8775 + 坏 base_url 8776，`8/8` 终态，`status_differences=0`，8766 项 `degraded/model_unavailable`。
- H47-A 短 query 提示未改；前端未改。

## 证据与复跑

- 分数链：`rag/answer/h47b3_chain.json`；报告：`rag/answer/h47b3_report.md`。
- 回归：`h47b3_dev_eval.json`、`h47b3_time_cases.json`、`h47b3_f0_check.json`、`h47b3_regression.json`。
- demo：`rag/answer/h47b3_demo/demo_final.json`。
```bash
~/search3_venv/bin/python -B rag/answer/h47b3_chain.py
cd rag/current && sha256sum -c SHA256SUMS
```
