# H29 报告：多 root 豁免 + judge 去重试

结论：多 root 豁免生效；judge 已去掉重试，最坏约 30.3s；test-010 命中 H28 的 2.73% 尾部降为 degraded，demo 首轮 7/8、复跑 8/8。
- 多 root：`艺术学院和新闻学院的招生`（12 字）roots=`新闻学院/艺术学院`，top-5 factor 全 1.0、top-50 factor 全 1.0；top-5 无新闻学院，属召回未进池，不是降权。
- `金融和法律的就业`（8 字）用 query-side 金融/法律→财政金融/法学院提示得到 roots=`法学院/财政金融学院`，top-5/50 factor 全 1.0；文档侧未新增树节点。
- `博士或硕士的报考`（8 字）无树 root（学历组由实体冲突处理），multi_root=false，tree factor 全 1.0；实体冲突 ×0.8 未改。
- 单 root 对照 `东方女子学堂招生简章`：root=艺术学院，top-5 factor `[1.0,0.75,0.75,0.75,0.75]`，top-5 与 H26 一致，单 root 系数未回退。
- judge：`call_llm` 已无 `for attempt in (0,1)` 重试，`LLM_TIMEOUT=30`；test-010 8 claims，judge 30.30s，`degraded/verification_unavailable`；尾部不再到 60s。
- demo：首轮 7/8（仅 test-010 同因 degraded），复跑 8/8、状态差异 0；8766 坏 base_url 仍快速 degraded。
- 回归：dev `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`；dev 的 tree changed/reordered 均为 0。
- 产物/复跑：`rag/h29/{h29_report.md,h29_multi_root.json,h29_judge.json,h29_dev_eval.json,h29_time_cases.json,h29_f0_check.json,demo_final_run1.json,demo_final.json,SHA256SUMS}`；依次跑 `h29_probe.py`、`h29_judge.py`、`h29_time_cases.py`、`h29_f0_check.py`、`h29_demo.py`。
- 说明：test-010 的 30.30s 含 30s 超时后的 HTTP 开销；这是“2.73% 降级换 60s→30s 上限”的直接代价。
- 红线：未改 AND/OR、时间 ×0.8、实体冲突 ×0.8、current 阈值、prompt/judge prompt/索引/sidecar；未读 test/HTML；8765/8766 已关闭。
