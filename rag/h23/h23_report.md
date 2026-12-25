# H23 报告：8766 降级核验 + 标题短语加权

结论：8766 的 `RAG_LLM_BASE_URL=http://127.0.0.1:9` 已生效，`/ask` 返回 `degraded/model_unavailable`（took `422 ms`）；8765 同 query `answered`（`26.4 s`），A 项通过。
- 短语：仅 ≤16 字短查询启用；jieba token 连续 n-gram 取 4–8 字、优先含中心词；top-50 content_page 按 title `1.6` / body `1.1` / none `0.85`，与时间/实体因子连乘。
- 短 query：命中 `女子学堂招生简章`；目标 `34.79→55.67`（rank 1）；清史 `24.12→20.50`、徐悲鸿 `21.18→18.00`、新闻学院 `15.45→13.13`。
- 失败原样：未命中文档统一 ×0.85，相对次序不变，top-5 组成未变；“清史/徐悲鸿跌出 top-5”未达成，仅分数下降 15%。
- 回归：dev doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；时间专项 `10/10`；F0 `4/4`；demo `8/8`（状态差异 0）。
- 性能：30 次 `/search` P50 `177.6 ms`、P95 `282.2 ms`、`0/30` 超 500。
- 复跑：`~/search3_venv/bin/python rag/h23/h23_eval.py`；`h23_time_cases.py`；`h23_f0_check.py`；`h23_demo.py`；`h23_phrase.py`。
- 未改 ×0.8、current 阈值、prompt/judge/索引/sidecar；未读 test/HTML。
