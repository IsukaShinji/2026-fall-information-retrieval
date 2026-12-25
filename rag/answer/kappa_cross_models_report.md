# 跨厂商裁判 κ 复验（300 对，人工盲标为参照）
| 裁判 | 厂商 | 覆盖 | B κ | C κ（异口径） | D κ | A+D 二值 κ | D 真假阳性(unrel+contra) | D 原始(s+p) / 线上放行(s) | A 原始一致率 |
|---|---|---:|---:|---:|---:|---:|---|---|---:|
| DeepSeek v4-pro（基线） | deepseek | 100.0% | 0.634 | 0.642 | 0.517 | 0.954 | 6/47 (12.8%) | 9/50 / 3/49 (6.1%) | 1.000 |
| gemini-4-hydrogen | gemini | 99.0% | 0.559 | 0.782 | 0.560 | 0.545 | 3/46 (6.5%) | 6/49 / 3/48 (6.2%) | 0.687 |
| gpt-6.3-astra | openai | 100.0% | 0.541 | 0.745 | 0.488 | 0.585 | 6/47 (12.8%) | 9/50 / 3/49 (6.1%) | 0.720 |
| claude-sonnet-5-5 | claude | 100.0% | 0.553 | 0.678 | 0.487 | 0.702 | 5/47 (10.6%) | 8/50 / 4/49 (8.2%) | 0.830 |
| 多数投票（3 模型） | — | 100.0% | 0.559 | 0.745 | 0.547 | 0.596 | 5/47 (10.6%) | 8/50 / 3/49 (6.1%) | 0.730 |
投票并列未计入：0 条（tie 单列）；计入 300/300。
A 组人工 100/100 判 support（中位 1.25 秒/条、无方差），κ 退化仅报原始一致率：gemini-4-hydrogen 0.687、gpt-6.3-astra 0.720、claude-sonnet-5-5 0.830、多数投票 0.730；外厂拒绝 17.0%–31.3% 提示同源 DeepSeek 裁判偏宽松。
分任务模型间 κ（同标签空间单算，废弃跨任务混算）：
- gemini-4-hydrogen | gpt-6.3-astra：A=0.847 / B=0.930 / C=1.000 / D=0.835 / A+D二值=0.919
- gemini-4-hydrogen | claude-sonnet-5-5：A=0.578 / B=0.749 / C=0.834 / D=0.792 / A+D二值=0.758
- gpt-6.3-astra | claude-sonnet-5-5：A=0.581 / B=0.686 / C=0.838 / D=0.815 / A+D二值=0.813
非全覆盖模型分任务缺口（MNAR 检查）：gemini-4-hydrogen 缺[A:1/100, C:1/48, D:1/50]
本轮解析/失败计数：gemini-4-hydrogen: parse_error=3, error=0；gpt-6.3-astra: parse_error=0, error=0；claude-sonnet-5-5: parse_error=0, error=0
口径：C 组基线为端到端系统最终状态、外厂为截断摘要独立 prompt，不可硬比；D 组人工真负例 47 条（unrelated 43 + contradict 4），线上 partial 按拒答处理。只作横向复核，不替换 E2b 主口径。
复跑：`~/search3_venv/bin/python -B rag/answer/kappa_cross_models.py --run --resume`
