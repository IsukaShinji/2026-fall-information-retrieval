# AGENTS.md — 本项目硬规则

## 1. 不重复低效动作

- 已过门步骤不重跑：C0/C1、C1.1/C1.2、doc/para 索引构建，除非用户明确发令。
- 每轮只改一个机制；不在同一轮同时改检索、切块与评测。
- 谨慎批量读 `~/search3_work/html`（631,350 文件不少）；只在必要时读取。
- 不随意重建 `full_index_v2` 或 `para_index_v1`；不轻易改原始数据与 `search3/提交_20261124/`。

## 2. 持久化

- 运行副本、日志、评测 JSON 写 `~/search3_work/rag/`；服务日志写 `~/search3_work/rag/logs/`。
- 生成文件用 `.tmp` + `os.replace`；不要直接覆盖。
- 每个任务完成，把代码/契约/报告复制到项目 `rag/<阶段>/`，并在 `SHA256SUMS` 记 sha256。
- 不放 `/tmp`；不把交付物留在 `/tmp`。



## 3. 缺料即报

- 缺文件、缺 Python 包、端口占用、权限错误：立即原样报告路径/错误，停止该步。
- 不静默替换数据源、不复制改写缺失模块、不反复重试同一失败命令。

## 4. 数据位置

- doc 索引：`~/search3_work/full_index_v2/full_index_544615_simhash.sqlite`（544,615）
- 段落库：`~/search3_work/para_index_v1/para.sqlite`（535,052 / 3,821,423）
- manifest：`~/search3_work/manifest_full_544615.csv`
- HTML：`~/search3_work/html/`（631,350）
