# H36 报告：清单全覆盖与矛盾修正
结论：交付清单 `72/636`、runtime `2/6` 均全过；0 字节文件 0；server 哈希未变。
- 清单：新建 h3/h7_2/h35；h7_3 补 8、h5i 补 2、h5j 补 1；runtime 单列。
- 清理：删除 `rag/e1/eval_map_v3_rerun.stderr` 并移除其清单条目；全仓 0 字节为 0。
- 数字：README/SUBMIT/数据卡/交接/任务板块/过程记录改为“见 EVIDENCE”；唯一口径为 `72` 份 `636` 条。
- 矛盾：G2 改“生成 1 次重试、judge 0 次，最坏 90 s + 检索”，§11 改 H17–H36；前端改 90 s。
- 旧件：根交接首行标过时；h13/h19/h23/h24 的 demo 标题与 Reproduction 已改对应阶段。
- 哈希：server `126a1f57…` 双份不变；index `21335706…` 项目与运行副本一致。
- 复跑：交付 `find rag -name SHA256SUMS -execdir sha256sum -c {} \;`；runtime 将文件名改为 `SHA256SUMS.runtime`。
