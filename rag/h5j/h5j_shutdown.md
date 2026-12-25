# H5j 收工存盘清单（2026-11-24）

## ① 产物位置与 /tmp 依赖

- [x] 项目产物在 `rag/h5j/`、`rag/current/`；运行副本在 `~/search3_work/rag/app/`。
- [x] H5j 未写 `/tmp`；未使用 `/tmp` 作为持久化路径。H5i 的一次临时校验文件已删除。
- [ ] 无头 Edge 临时 profile 未能完全删除：删除时文件被运行进程锁定（详见 ④）。

## ② 全部 SHA256SUMS

- [x] `rag/` 下全部 36 份 `SHA256SUMS` 已重算并校验：`356/356`。
- [x] 明细：`rag/h5j/h5j_hashes.json`；`current`、`h5i`、`h5j`、`h5f` 均通过。

## ③ 残留清理

- [x] 项目 `rag/` 与运行区 `~/search3_work/rag/` 的 `__pycache__` 已删除。
- [x] `rag/` 与 `~/search3_work/rag/` 下 `*.tmp`、`*.part`、`*.swp` 为 0。
- [x] H5i 失败留下的空 `h5i_ui_400.html` 与 `.stderr` 已删除。

## ④ 服务、Edge 与监听

- [x] 8765 与 8766 已关闭，当前无监听。
- [x] 9222/9223/9224 从 WSL 侧无监听。
- [ ] 无法调用 Windows `taskkill`：`/run/WSL` 为空，`WSL_INTEROP=/run/WSL/415_interop`，任何 `cmd.exe`/`powershell.exe` 均报 `UtilBindVsockAnyPort:307`。
- [ ] `h5i_edge_profile`、`h5i_edge_profile3` 仍有被锁定文件，无法完整删除；Windows 侧需在任务管理器结束残留 `msedge.exe` 后再删目录。

## ⑤ sync 与三库 mtime

- [x] 已执行 `sync`。
- [x] doc 索引：`2026-11-14 19:47:11 +0800`，`2,001,960,960 B`。
- [x] 段落库：`2026-11-20 23:10:13 +0800`，`8,947,134,464 B`。
- [x] date sidecar v2：`2026-11-24 13:43:49 +0800`，`198,447,104 B`。
- [x] 三库 mtime 均早于 H5j 开始时间，未发生写入。

## ⑥ 收工确认

- server：`rag/current/server.py` = `~/search3_work/rag/app/server.py` = `460e68905997dc0417ec63a24947df21f384e05a166ebab39258d4b4abed605f`。
- run.sh：`68685869a66ca034c4fd0a46b8890e47676afbbe977b027c12c9851b63814d3b`。
- index：`6d8aa1d860eaee5882da7f8f29ad633ebd55c97c6c8a68e8ab7538d7dcd7c028`。
- 监听端口：`8765/8766/9222/9223/9224` = 无。
- WSL：可关闭；但 Windows 侧无头 Edge 进程未由本会话关闭，关闭 WSL 后请在 Windows 任务管理器确认没有残留 `msedge.exe`。
- 下次起点：`rag/h5j/h5j_report.md` + `项目文档/期末项目_任务板块.md` §52。
