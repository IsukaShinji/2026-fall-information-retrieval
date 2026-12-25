# H21 23:36 unsupported 溯源、MANIFEST 与 run.sh 修正

**结论**：23:36:08 实际是纯符号 `！！！` 的 400，不是 unsupported；23:30–23:40 的真正 unsupported 是 23:33:52 短 query 与 23:35:24 `清史国际`。两次 judge 均正常返回（16.338s / 11.432s，均 <30s，无 `judge_error`），属于真 unsupported，不是超时、解析失败或 degraded。
- 证据行：`d0_access.jsonl` 第 1372、1382、1389 行；`h17_8765.log` 仅 4 行启动日志，无请求明细。
- 23:33:52 短 query：HTTP 200、`refused/unsupported_claim`、evidence/citation `5`、judge `16338.283 ms`、generation `5041.581 ms`、support `0.777778`（7/9 对）；claims 数未落盘。
- 23:35:24 `清史国际`：HTTP 200、`refused/unsupported_claim`、evidence/citation `5`、judge `11431.656 ms`、generation `4300.167 ms`、support `0.5`；claims 数未落盘。
- claim 正文不可还原：访问日志不保存 `verification.claims`，服务日志只有启动 4 行；无法输出被判不支持的 claim 原文与对应证据，未伪造。23:38:42 同一短 query 复跑 answered、support `1.0`，说明是 judge/生成非确定性的一次判定。
- 23:00–24:00 `/ask` 分布：21 次，answered 11、refused 7（generator_insufficient 5 + unsupported_claim 2）、degraded 1、HTTP 400 2。
- 23:36:08 的 400 是 `！！！`，took `0.992 ms`；不是 unsupported。
- MANIFEST 第 41 行 server 改 `0eb9227b…`、第 43 行 index 改 `7162d14a…`；顶部补 H20/H21，复验表补 h18/h19/h20 入口；current/SHA256SUMS 重算 6/6。
- run.sh 第 43 行已加 `-B`；`工具/search3/__pycache__` 已删；起服实测 `/health` 200、`pycache_count=0`。
- 当前哈希：server `0eb9227b…`、index `7162d14a…`、run.sh `07d84e95…`、MANIFEST `7ad39a97…`；三库 mtime 未变。
- 尾部风险：本小时 judge 最长 `26690.608 ms`（23:40:53），距 30s 仅 3.3s；可考虑把单次超时降到 20s 以更快降级，但会增加 `verification_unavailable`，本轮不改。
- 复跑：`sed -n '1372p;1382p;1389p' ~/search3_work/rag/logs/d0_access.jsonl`；`bash rag/current/run.sh --port 8765`；`cd rag/current && sha256sum -c SHA256SUMS`。
