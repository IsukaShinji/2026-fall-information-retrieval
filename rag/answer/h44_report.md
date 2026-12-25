# H44 报告：g1 解绑与 57/57 对齐
结论：解绑合理；g1 只绑定阶段自身与评测相关 10 项，顶层文档更新不再造成跨层校验震荡，清单结构就此冻结。
解绑：删除 `../README.md`、`../EVIDENCE.md`、`../SUBMIT.md` 三条并加注释“顶层文档不归阶段清单绑定”；复跑 `(cd rag/g1 && sha256sum -c SHA256SUMS)`，结果 `10/10`。
数字：EVIDENCE/README/SUBMIT/STOP/h42_report 的 `56/56` 统一为 H43 实测 `57/57`；复跑 `rg -n '57/57|56/56'` 核对。
记录：交接说明、13-期末RAG、任务板块、NEXT 各补 H43：`3d436cd1…`、`57/57`、demo `8/8`、去重 `18→0`。
回归：current `7/7`、server 双份 `3d436cd1…`、缓存 0、无监听；未改代码/检索/prompt/judge/索引/sidecar，未读 test。
