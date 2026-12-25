# 工具/search3：作业 3 索引/检索/LTR 脚本归档

> 2026-11-15 建立。这里是从 `~/search3_work/logs/` 复制、并把原先散在 `工具/` 根下的作业 3 专用脚本移入后的 **E 盘归档副本**。
> 运行环境仍是 WSL Ubuntu + ext4；E 盘是 9p，重活不要在项目目录里跑。

## 路径约定

- 给定材料：`/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/search3/work3/`
- 运行数据：`~/search3_work/`（全量索引 `full_index_v2/full_index_544615_simhash.sqlite`、manifest、HTML 副本、日志）
- `ltr_b_v2.py` 的 `BASE` 已改为 `PROJECT / 'search3/work3'`；其余历史脚本仍保留 `~/search3_work/...` 绝对路径。
- `verify_submission_v3.py` 优先导入同目录脚本；`ltr_b_v2.py` 也优先用同目录的 `query_full_index_v2.py`。

## 脚本分组

| 组 | 脚本 |
| --- | --- |
| 语料/覆盖/manifest | `analyze_coverage_gap.py`、`classify_gap.py`、`resolve_redirect_gap.py`、`build_manifest_sample.py`、`build_manifest_full.py`、`monitor_html_copy.py` |
| pilot/计时/lxml | `run_pilot_1000.py`、`run_pilot_ext4.py`、`run_parallel_ext4.py`、`run_lxml_ab.py`、`test_fts5_tx.py`、`text_length_quantiles.py` |
| FTS5/全量索引 | `prepare_fts5_5000.py`、`build_fts5_5000.py`、`build_full_index.py`、`build_full_index_v2.py` |
| 查询/e2e/回读 | `query_full_index.py`、`query_full_index_v2.py`、`e2e_5000.py`、`e2e_5000_postprocess.py`、`export_runs_v2.py`、`verify_xlsx_v2.py`、`eval_dedupe_ndcg.py` |
| 调参/LTR | `grid_b_v2.py`、`ltr_b_v2.py`、`ltr_b_v3.py`、`eval_b0_linear.py`、`eval_map_v3.py`、`export_ltr_v2.py`、`export_ltr_v3.py` |
| 提交/合规 | `sanitize_submission_v3.py`、`audit_submission_v3.py`、`verify_submission_v3.py` |

## 注意

- 这些脚本按历史原样归档，未做通用化；部分路径写死本机 WSL 目录。
- 不包含全量索引、HTML、manifest 或日志；这些仍在 `~/search3_work/`。
- 运行前先读 `项目文档/全过程记录/11-作业3搜索引擎构建.md` §98，不要重跑全量索引或 PageRank。
