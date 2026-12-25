# H34 报告：page_class 平均段长判据与诊断清零
结论：版本与诊断修复完成，H32-021/035 保持改善；但 H32-008 首位“教育公告”未被 `<80` 判据覆盖，该条验收失败。
- page_class：`count>=2` 且 `total>=500` 时按 `avg_len=total/count` 判定，`<80` 为 `list_page`、`>=80` 为 `content_page`；单段页保留 `total>=800` 规则。
- H32-008：首位仍为“教育公告 - 人才培养”；实测 `count=5`、`total=856`、`avg_len=171.2`，按题定规则仍判 `content_page`，top-1 未变化。未改阈值、未加特判。
- H32-021：首位仍为 2024-2025 学年选课预通知，不再是历史学院 list_page；H32-035：空标题仍在第 5 条“无标题”。
- 诊断：`not_in_window` 探针 `changed=false/list_downweighted=0`；`not_has_recent` 探针同为 `false/0`；可见范围提前返回也同步清零。
- 回归：dev doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；时间专项 10/10 产出；F0 `4/4`；demo `8/8`、状态差异 0。
- 版本：`VERSION=h34-20261126`；server `126a1f57…`，双份一致；未改实体树系数、时间 `0.8/0.9`、current 阈值、排序公式、prompt/judge/索引/sidecar。
- 文档：EVIDENCE/README/SUBMIT/数据卡补 H33/H34，G2 §11 增 H33/H34；全仓归档口径 `68` 份 `603` 条、`603/603`。
- 产物：`rag/h34/{h34_cases.json,h34_cases.py,h34_dev_eval.json,h34_time_cases.json,h34_f0_check.json,h34_eval.py,h34_demo.py,demo_final.json,demo_final.md}`。
- 复跑：起 8765/8766 后运行 `~/search3_venv/bin/python -B rag/h34/h34_cases.py`、`h34_demo.py`；离线回归运行 `h34_eval.py`。
- 下一候选：若必须修 H32-008，需把阈值提高到 `>171.2` 或改用行级/链接密度判据；本轮按红线不改。
