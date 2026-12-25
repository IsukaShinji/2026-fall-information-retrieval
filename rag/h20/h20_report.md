# H20 非确定性实验（只读）

**结论**：生成与 judge 均为 `temperature=0`，未设置 `top_p`/`seed`；10 次 `/ask` 全部 answered、unsupported 0，演示在“状态与证据”层面可复现，不需要改温度或固定 seed。
- 采样参数：`call_llm` 请求体只有 `model`、`messages`、`temperature: 0`，无 `top_p`/`seed`；生成模型 `deepseek-flash`，judge 模型 `deepseek-v4-pro`，judge base/key 未独立配置，独立性为 `same_key`、`self_judge=false`。
- 重复实验：短 query 5/5 为 answered，claims `8/7/8/8/8`，citations 均 5，reason 均 null，unsupported 均 0；完整 dev-001 5/5 为 answered，claims 均 3，citations 均 5，unsupported 均 0。
- 比例：answered `10/10 = 100%`；unsupported `0/10 = 0%`。短 query 与完整 query 各自 5 次答案文本均不完全相同，但引用集合 5/5 次完全一致；差异是措辞和 claim 切分，不是证据或状态变化。
- 模型/缓存核查：10 次均在同一服务进程内，响应中的 `model`/`judge_model` 始终分别为 `deepseek-flash`/`deepseek-v4-pro`，未切换模型；`call_llm` 无响应缓存逻辑，缓存只用于检索计划、日期和页面分类。
- 内容核查：短 query 5 次 citations 均为 1–2 art 简章、3–5 清史页面；所有 claims 的引用只用 [1]/[2] 的 art 内容，没有 claim 引用 [3]–[5]，因此未出现“召回漂移导致的有据错答”；清史页面是未被答案使用的召回噪声。
- 判断：0 次 unsupported，按任务规则记为稳定，不改 `temperature`/seed；若演示要求逐字一致，当前服务不能保证，但状态、引用数和引用集合稳定。
- 复跑：`bash rag/run.sh --port 8765`；`python3 rag/h20/h20_run.py`。原始逐次响应见 `rag/h20/h20_repeat.json`；未改 server/索引/prompt，未读 test。
