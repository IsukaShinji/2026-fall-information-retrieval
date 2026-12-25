# 全过程记录 07：Week8 材料与开源检索方案

> 覆盖 §94。拆分后新增的阶段文件；当前入口见 [`00-总览与索引.md`](./00-总览与索引.md)。

<a id="s94"></a>

## §94 Week8 三份新材料入库（2026-10-29）

### 94.1 输入与提取

`课件/` 新增 3 份文件，均为 2026-10-29 19:44 左右落盘：

| 文件 | 类型/页数 | 处理 |
| --- | --- | --- |
| `课件/Week8-内容索引子系统（续）.pdf` | PDF / 60 页 | `pdftotext` 逐页提取 |
| `课件/Week8-Reading-mapreduce-osdi04.pdf` | PDF / 13 页 | `pdftotext` 逐页提取 |
| `课件/开源检索方案介绍.pptx` | PPTX / 10 页 | 新增 `课件/*.pptx` 支持，按幻灯片 XML 提取文本 |

- 运行 `python3 工具/pdf_to_kb.py`：新增 3 / 跳过 30 / 失败 0，manifest **30→33**。
- 为纳入 PPTX，`工具/pdf_to_kb.py` 做了最小扩展：PDF 继续全仓扫描，PPTX 只扫描 `课件/`；
  显式排除 `去年经验/2025编程集训/课件/Overleaf示例.pptx`，不把旧集训演示件混入课程知识库。
- PPTX 提取使用 Python 标准库 `zipfile` + `xml.etree.ElementTree`，不引入新依赖；
  按 `ppt/slides/slideN.xml` 的数字顺序输出 `===== [p.N] =====` 页标记。
- PPTX 的图片/截图不做 OCR；依赖图片内代码的材料在摘要中明确标为未核验。

### 94.2 新摘要

| 摘要 | 覆盖 |
| --- | --- |
| `课件+材料知识库/知识总结/Week8-内容索引子系统（续）.md` | 60 页逐页读取；p.32/p.37/p.38 看图核验 |
| `课件+材料知识库/知识总结/Week8-阅读材料（MapReduce）.md` | MapReduce OSDI 2004，正文逐页读取；附录代码未逐行核验 |
| `课件+材料知识库/知识总结/开源检索方案介绍.md` | PPTX 文本逐页读取；截图内命令未 OCR |

Week8 课件覆盖：
并行索引与 MapReduce、posting 压缩（delta、unary、Elias-\(\gamma\)、Elias-\(\delta\)、v-byte）、
TAAT/DAAT 查询处理、MAXSCORE 和 WAND。

### 94.3 发现与课程信息

- p.32 的文字说明“`x` zero bits followed by 1”与同页一元编码表、p.39 总结冲突。
  已渲染 p.32 核验；摘要采用表格口径：数字 \(x\) 编码为 \(x\) 个 `1` 后接 `0`。
- p.59 指定阅读：MapReduce OSDI 2004；教材第 4 章、5.2、5.3；参考书第 5 章。
- p.60 通知第 10 周大作业 Proposal：第 10 周组队/研究计划 5%，第 15–16 周课堂展示 15%，第 16 周代码 10%。
  这是课程通知，不改变作业 1–3 的既有交付口径。
- `智能信息检索导论` 的 `作业要求/课程要求.md` 已同步本地材料清单和最后更新时间；未改写既有作业原文。

### 94.4 边界

- 未修改 `crawler/data/`、PageRank、爬虫代码、交付 CSV 或原始 HTML。
- 未安装 Pyserini、Faiss、Transformers、reranker，也未启动索引、检索或 RAG 实现。
- 本阶段只完成材料提取、精读摘要和文档同步。
