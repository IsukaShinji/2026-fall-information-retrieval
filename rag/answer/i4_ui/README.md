# I4 演示副本
- 起服：`bash rag/answer/i4_ui/run_demo.sh`
- 附件卡（搜索模式）：`高礼研究院金融科技双学位实验班2024年招生简章`
- 句级高亮（问答模式）：`劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？`
- 两段进度（问答模式）：`中国人民大学高瓴人工智能学院2022年优秀大学生夏令营的申请条件是什么？`
- 仅演示副本，非交付基线。
- 无 LLM key 可直接离线启动验证 `/health` 与 `/search`（`/ask` 返回 200 `degraded` / `llm_not_configured`）；日志默认写 `~/search3_work/rag/logs/i4_ui_run.log`（可用 `RAG_DEMO_LOG` 覆盖），不在仓库生成 `run_demo.log`。
- 停止：执行脚本打印的 `kill PID`，或在前台按 Ctrl-C。
