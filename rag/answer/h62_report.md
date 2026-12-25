# H62 报告（2026-11-28）
结论：通过。最终 server `3d4a44610d8cd4e8d032671a9ab60e5e9b0b3eec76406e232c5bfeb6cd42dea3`，运行副本同哈希。
改动：三处 `visible` 早退删除，top-50 全量因子后再 dedupe/补位；邻段上限 800→500（首段<500 时合并后截断），补位行仍带乘后分。
性能：初测 p95 `483.80/488.67 ms` 高于门槛 `482.22 ms`；仅加纯函数 `_scan_entities` 有界 LRU 后，p95 `287.74 ms`（`0.716×`），超500 `0/600`。
H57-03：镜像移除 `6`，第5–10名 `backfill=true`；`time/entity/tree=1.0`、`phrase=1.1`、combined `1.1`（前三类本查询未触发，已计算非漏算）。
dev：answered `17/18`，support `1.0`；doc17 `14/17`、hit_all `11/17`、MRR `0.5343`；时间 `10/10`；F0 `4/4`。
judge：dev-017 `10.097 s`；本批 max `15.811 s`，均 `<45 s`。
demo：`8/8` 差异 `0`；test-007 首条 `2021-09-06`；8766 degraded。
抽样：实体 `6/6`；50条异常 `8`（≤9）；超语料拒答 `10/10`。
证据：`h62_factors.json`、`h62_bench.json`、`h62_dev.json`、`h62_demo/demo_final.json`、`h62_entity6.json`、`h62_sample50.json`。
重跑：`~/search3_venv/bin/python -B rag/answer/h62_factors.py`；`~/search3_venv/bin/python -B rag/answer/h62_dev.py`；`~/search3_venv/bin/python -B rag/h5g/h5g_bench.py --port 8765 --rounds 30 --warmup 3 --out rag/answer/h62_bench.json`；`~/search3_venv/bin/python -B rag/answer/h62_sample50.py`；`~/search3_venv/bin/python -B rag/answer/h62_demo.py`。
