# P5 i4_ui 两处文案对齐
结论：仅改 `rag/answer/i4_ui/static/index.html`，两项验收通过；`i4_ui/server.py` 未变。
- 静态页：改前 `da269e40…` → 改后 `3214ce76…`；server 保持 `384d0477…`。
- PR 徽章：显示 `PR 0.000xx（不参与排序）`，始终设 `title="PageRank 仅展示，不参与排序"`；窄屏保留数值并显示 `· 排序外`。
- 页脚：已改为“检索结果来自本地校园网页索引 · 来源卡只展示核验后的发布日期，仅时间类查询用于降权，缺失时标为‘时间未知’”；`CURRENT_YEAR=2026` 保留。
- I4.4：`pass=true`，3 个有附件页均渲染，3 个无附件页无块，同 sha1 仅 1 次请求。
- I4.5：`pass=true`，启动 `4395 ms`，3/3 HTTP 200，附件非空；断言脚本未改，无需同步断言。
复跑：`bash -c 'bash rag/answer/i4_ui/run_demo.sh >/dev/null 2>&1 & p=$!; for i in {1..60}; do curl -fsS http://127.0.0.1:8767/health >/dev/null 2>&1 && break; sleep .2; done; node rag/answer/i4_4_ui_check.js; kill $p; wait $p 2>/dev/null; ~/search3_venv/bin/python -B rag/answer/i4_5_demo_check.py'`
