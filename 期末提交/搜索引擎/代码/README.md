# 校园网页搜索引擎核心代码（作业 3）

- **课程**：智能信息检索导论（2026 秋）
- **作者**：IsukaShinji
- **学院**：中国人民大学高瓴人工智能学院

本目录为随《校园网页搜索引擎技术报告》一同提交的核心源码，基于作业 1 爬虫产出的本地网页语料与 PageRank 结果构建，涵盖倒排索引构建、检索排序、两阶段近重复过滤、结果导出核验，以及离线代理评测与排序学习（LTR）消融脚本。本包不含爬虫源码、原始 HTML 语料与 GB 级 SQLite 索引文件。

## 文件清单

| 文件 | 职责说明 |
| --- | --- |
| `build_manifest_full.py` | 从抓取库生成去重后的 544,615 篇唯一文档清单 |
| `run_pilot_1000.py` | 公共工具模块：HTML 正文抽取、64-bit SimHash 与 8-gram Jaccard |
| `build_full_index_v2.py` | 8 进程并行构建 SQLite FTS5 contentless 倒排索引与 SimHash |
| `query_full_index_v2.py` | `jieba` 分词、泛词剔除、AND/OR 回退、BM25+PageRank 融合与两阶段去重 |
| `export_runs_v2.py` | 批量导出 168 条测试查询 top-10 结果至 xlsx（`run1` / `run2`） |
| `verify_xlsx_v2.py` | 导出结果的格式、行数与重复项基础检查 |
| `verify_submission_v3.py` | 提交文件 12 项结构核验（URL 合法性、截断长度、零重复等） |
| `audit_submission_v3.py` | xlsx 压缩包与单元格级合规审计 |
| `eval_dedupe_ndcg.py` | 去重策略与 nDCG@10 离线代理评测 |
| `eval_b0_linear.py` | 纯 BM25 与 BM25+PageRank 线性融合对比（配对检验） |
| `ltr_b_v2.py` | Pointwise 排序学习消融脚本（过拟合未合入最终提交） |
| `ltr_b_v3.py` | Pairwise 排序学习消融脚本（过拟合未合入最终提交） |

## 环境与依赖

- Python 3.10+（开发与全量运行环境为 WSL Ubuntu + ext4 本地盘）
- 必需依赖：`numpy`、`jieba`、`openpyxl`
- 可选依赖：`scikit-learn` / `lightgbm`（仅运行 `ltr_b_v2.py` / `ltr_b_v3.py` 消融脚本时需要）

## 运行说明

- 本代码包为历史运行版本归档，不含原始网页 HTML、SQLite 索引文件（`full_index_544615_simhash.sqlite`，约 2.00 GB）与导出 xlsx。
- 部分脚本保留了开发环境的默认路径（如 `~/search3_work/...`），复用时请通过命令行参数或顶部路径常量指向实际数据目录。
- `eval_dedupe_ndcg.py` 与 `ltr_b_v2.py` 离线复跑时依赖前置作业的 `urlnorm` 模块（`from crawler import urlnorm`），本包仅收录搜索引擎核心代码，不包含作业 1 爬虫源码。
