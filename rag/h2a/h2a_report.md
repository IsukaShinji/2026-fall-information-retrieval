# H2a 报告（2026-11-24）
**结论**：H2a 功能 PASS，verdict=`PASS_WITH_KNOWN_DATE_MISMATCH`；唯一差异是 test-007 的 sidecar 日期不是 2021-09-30。
- 运行态：`h2a-20261124` + prompt v1；未改 scorer、排序、证据选择、拒答或 prompt。
- `/search`：10/10 条带 `pub_date/date_source/date_confidence/validity`；rank、sha1、score 与 F0 基线逐项一致。
- `/ask`：8 条 demo 的 citations 均带四字段；7 条 8765 + 1 条 8766 降级状态与 G2 完全一致（mismatch=0）。
- 页面 badge：test-007 来源卡 5/5 触发 stale，年份为 2021×4、2014×1；搜索卡验证了正常日期、`日期异常`、null 回退 maxYear 三分支。
- test-007：sidecar `pub_date` 为 4×`2021-09-06` + 1×`2014-09-19`；`2021-09-30` 是正文中的申报截止日，不是发布日期。
- 原样门禁“sidecar 日期=2021-09-30”记为 `FAIL_KNOWN_MISMATCH`；可验证的是“年份 2021 + 5 年前 badge”，该部分 PASS。
- 文档：README 已改为 `10 条 suspect_future（libproxy 6）`；H1.2 报告、期末总报告、交接入口已补“2012 年 15,569→8,049、R3 拦 2,567 条迁移日”的解释。
- 未重跑 `eval.sh`：`g1_eval.py::e2a_level` 会读取已冻结的 `queries_test.jsonl`，违反“不读 test”红线；H2a 未改 evaluator 的输入 schema。
- 复现 API：`~/search3_venv/bin/python rag/h2a/h2a_verify_api.py --ui-js '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag/h2a/h2a_ui_inject.js'`。
- 复现 UI：`powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'E:\大学学习\大三\大三第一学期\智能信息检索导论\rag\h2a\h2a_verify_ui.ps1'`。
- 产物：`server.py`、`static/index.html`、`h2a_report.md`、`h2a_demo.json`、`h2a_verify_api.py`、`h2a_verify_ui.ps1`、`h2a_ui_inject.js`。
