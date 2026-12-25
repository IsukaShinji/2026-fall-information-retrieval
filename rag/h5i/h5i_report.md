# H5i 报告（2026-11-24）
**结论**：PASS；judge key 独立、前端 400 分支、flash 评估与两处边界均已落地，检索/排序/默认 judge 未改。
- judge key：`call_llm(api_key=...)`；生产 judge 用 `RAG_LLM_JUDGE_API_KEY or RAG_LLM_API_KEY`，`JUDGE_BASE` 与独立 key 同时存在才算 `cross_provider`，缺 key 记 `same_key`。
- 401 冒烟：假 judge key 下 `/ask` 返回 200 `degraded` / `verification_unavailable` / `judge_error=http_401`，`/health` 仍 200，日志无 key/Bearer（`h5i_judge401.json`）。
- 前端 400：`runAsk` 先判 `httpStatus===400`，显示“查询无有效词项，请换一种问法”，不降级、不补发 `/search`；下划线 `___` 的 `/search` 与 `/ask` 均 400（`h5i_api.json`、`h5i_ui.json`）。
- flash judge：300 条冻结标签，A `0.0`（v4 无定义）、B `0.540541`（v4 `0.634202`）、C `0.753846`（v4 `0.641791`）、D `0.418084`（v4 `0.516908`）。
- 延迟：74 次批量调用 mean/p95 `3015.51/9558.42 ms`；单条等效 mean/p95 `737.49/1911.68 ms`，wall `224.72 s`。默认 `RAG_LLM_JUDGE_MODEL` 仍为 `deepseek-v4-pro`。
- 口径：C 是 flash 严格三态新判定（不读 `answerable/should_refuse`），不是原 `final_status` 映射；A 人工 100/100 support，κ=0 不等于“比 v4 差”；19xx 前端仍“年份未知”，后端重排可用。
- 时间/分词：`去年报到之前` → `historical_upper/2025`，`今年报到之前` → `current`；`___` 与纯标点统一空计划 400（`h5i_unit.json`）。
- 回归：单测 `25/25 + 7/7`；dev doc17 `14/17`、hit_all `11/17`、MRR `0.5294`；F0 四题一致；时间专项 `10/10` 不变。
- 部署：`rag/current/server.py` 与运行副本同 `6aae8d2e…`，index 同 `6d8aa1d8…`；`run.sh` 实测 `/health h5i-20261124`、下划线 400；8765 已关闭。
- 未改：×0.8、current `<2020`、排序公式、prompt/judge prompt、索引/sidecar、默认 judge 模型；未读 `queries_test.jsonl`。
- 复现：`~/search3_venv/bin/python rag/h5i/h5i_unit.py`；`... h5i_time_cases.py`；`... h5i_f0_check.py`；`... h5i_api_check.py`（8765）；`node rag/h5i/h5i_ui_400.js`。
- 复现续：`set -a; . ~/.config/rag_llm.env; set +a; ~/search3_venv/bin/python rag/h5i/h5i_judge_flash.py --fresh`；假 key 版 401 用 `h5i_judge_401.py`。
- 失败原样：Windows/WSL 互操作本轮报 `UtilBindVsockAnyPort:307`，Edge 实机未起；前端 400 改由实际内联 JS + DOM harness 执行验证（只发 `/ask?q=___`，0 结果卡）。
