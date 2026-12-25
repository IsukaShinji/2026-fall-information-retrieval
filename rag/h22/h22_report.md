# H22 报告：报告与文档补 H17–H21

结论：G2 报告 §11 五项齐全，数据卡补 H20/H21 两行，README/SUBMIT 补 h20–h22 与 60,960,286 B，交接说明同步到 H22；全仓 57 份 485 条全部通过。
- G2：`rag/g2/报告_期末项目.md` §11 覆盖 /page 只信 sha1 + 校内白名单 + HEAD 2 s + 存档回退、dev-001 4 存档/1 原站、短 query 漂移、temperature=0 非确定性、judge max 26.691 s；§7 补第 13/14 条限制。
- 数据卡：`rag/h6/report_data_card.md` 补 H20（10/10 answered、5/5 引用一致）与 H21（21 次分布、judge max 26.691 s）两行。
- 文档：`rag/README.md`、`rag/SUBMIT.md` 目录/阶段补 h20/h21/h22，体积 60,960,286 B（58.14 MiB）；`项目文档/期末RAG_交接说明_20261124.md` 标题与补记同步。
- 哈希：重算 g2、h6、g1（README/EVIDENCE/SUBMIT）；全仓 `find rag -name SHA256SUMS -execdir sha256sum -c SHA256SUMS \;` → 57 份 485 条 485/485。
- 未改 server/前端/检索/时间/实体/prompt/judge/索引/sidecar；未读 test。
