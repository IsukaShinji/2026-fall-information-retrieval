# P0 运行时源码归档 + 运行区契约
结论：六件齐备；`c0_build.py`（23,107 B）已补档；两个 eval 模块与切块器已归档且逐字节一致，两份 logs 脚本与仓库一致，未创建 `.runtime.py`。
| 6 条布点 | 存在 | sha256 |
|---|---|---|
| `~/search3_work/logs/run_pilot_1000.py` | 是 | `d0cd64f5654b7bf2762eb0ee4c81ead5dd966eac039766c0211ce5d82c9931f0` |
| `~/search3_work/logs/build_full_index_v2.py` | 是 | `60ddd299aa05da4e0a49e516b2ba5b37bc9e99f2cf070c54520e42c6ba2d49be` |
| `<repo>/工具/search3/query_full_index_v2.py` | 是 | `850f5b4ee1b1839b561cae7e9b83996a0eddb1c30c3b6d3d4cddf923f8442f8e` |
| `~/search3_work/rag/c0_5/c0_5_eval.py` | 是 | `fd80ec3208b4d335abf246abbc77f11777355960f03253bf2c7c1c4422e95fa7` |
| `~/search3_work/rag/c0/c0_eval.py` | 是 | `10d1953117b44d452e86a46ff7962675b249b1ff48559be967e5984cb253d4f5` |
| `~/search3_work/rag/c0/c0_build.py` | 是 | `a310f14552e772e44bcd76c7d199a15773b79919a331287a1e0e5546766e86c8` |
- 归档：`rag/answer/p2_runtime/c0_5_eval.py` `fd80…`；`c0_eval.py` `10d1…`；`c0_build.py` `a310f145…`（23,107 B），均与运行区逐字节一致。
- logs 对照：`run_pilot_1000.py` runtime/repo 均 `d0cd…`；`build_full_index_v2.py` 均 `60dd…`。
- README 已增「运行区契约」：6 条校验、3 个只读库、5 条布点 cp；Q 从仓库直读。
- 2026-12-14 封板修复：`rag/current/server.py` 与 `rag/answer/i4_ui/server.py` 改为多级 PROJECT 路径探测并补 `c0_build.py` 预检；无 LLM key 时打印告警进入离线模式（`/health`、`/search` 200，`/ask` 200 `degraded` / `llm_not_configured`）；`run.sh` 不再 exit 2。**仅工程可移植性/离线启动修复，未改动任何检索、排序、打分、prompt、核验或评测逻辑。** 运行区 `~/search3_work/rag/app/server.py` 已同步为同哈希。
- P0.3：8765 启动到 `/health` `5443 ms`、`/health 200`、`/search 200`；停服后端口无监听，未调 `/ask`。
复跑（配置 key）：`set -a; . ~/.config/rag_llm.env; set +a; bash rag/current/run.sh --port 8765`；离线：`env -u RAG_LLM_API_KEY -u RAG_LLM_BASE_URL -u RAG_LLM_MODEL RAG_ENV_FILE=/nonexistent bash rag/current/run.sh --port 8765`
