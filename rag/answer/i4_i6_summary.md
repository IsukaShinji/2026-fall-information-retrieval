# I4–I6 汇总
- I4.1 过：附件端点 5 命中/5 空/0 异常，冷 p95 8.741 ms、热 1.277 ms；复跑 `~/search3_venv/bin/python -B rag/answer/i4_1_attachments.py`。
- I4.2 过：3/3 句级高亮命中数字/专名，阈值 0.35；复跑 `node rag/answer/i4_2_highlight_check.js`。
- I4.3 过：3/3 首屏 154.998–445.227 ms，真实两段计时；复跑 `node rag/answer/i4_3_progress_check.js`。
- I4.4 过：3/3 有附件渲染、3/3 无附件无块，同 sha1 仅 1 次请求；DOM 证据 `rag/answer/i4_4_ui_check.json`，复跑 `node rag/answer/i4_4_ui_check.js`。
- I4.5 过：按 README 从零起服 4885 ms、3/3 query 200、附件非空；复跑 `~/search3_venv/bin/python -B rag/answer/i4_5_demo_check.py`。
- I5.1 不过：23 条 answered 22/23、support 1.0 均不变，49 个截断尾仅消除 42，不值得合并；复跑 `~/search3_venv/bin/python -B rag/answer/i5_1_shadow.py`。
- I6.1 不过：四档全部破门，最优档仍 point 86/109、dev MRR 0.534314；复跑 `~/search3_venv/bin/python -B rag/answer/i6_offline.py`。
- I6.2 不过：27/118 前排翻转但 L0 R@10 74→71、dev any 14→13；复跑 `~/search3_venv/bin/python -B rag/answer/i6_offline.py`。
- 合并建议：不建议把 I5/I6 合入运行链路；I4 仅保留副本演示，`rag/current` 三元组不动。
