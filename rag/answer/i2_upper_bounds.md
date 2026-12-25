结论：17 条 para_miss 实测 gold 文档名次为 6/6/1/4（≤5/6–10/11–20/21–50），与给定 6/5/4/2 不一致，以实测为准。
T0 去重前 17/17、去重后 14/17；T1 top30/50/80 raw 14/16/16，∩T0 后 12/14/14；/ask 可引用 1/17。
T2 top-5 文档内含 gold = 6/17（选段 6、选文档 11）；T3 oracle top-5 = 3/17，可兑现 2/17。
池规模 p50 392（给定 401，不一致）/ p95 636 / max 922；T3 是 oracle，不可直接兑现，T1∩T0 才是现有池可兑现上限；50 对文档级与 top5 内 40 对均不划算。
算力：无 numpy，按 11 核×16 FLOPs/cycle×3.0 GHz×60% ≈ 316.8 GFLOPS 估算（非实测）；pip 无镜像/缓存，torch CPU wheel≈200MB，onnxruntime 未见于 venv。
| 模型 | seq512 单对 ms | 40 对 s | /search 余量89ms* | /ask 10s |
|---|---:|---:|---|---|
| 22M | 71.111 | 2.84 | 不可行 | 可行 |
| 278M | 898.586 | 35.94 | 不可行 | 不可行 |
| 568M | 1835.96 | 73.44 | 不可行 | 不可行 |
/search 三档 40 对均不可行；/ask 仅 22M 全 seq、278M@128(≈8.99s) 可行；完整预算见 JSON；7 条 over_refusal 仅检索侧，不翻转。
*89 ms = I1 `/search` p95 255.75 ms 距 345 ms（+20% 回归门）余量 89.25 ms；距 500 ms SLO 余量 244.25 ms。
复跑：~/search3_venv/bin/python -B -c "import json;print(json.load(open('rag/answer/i2_upper_bounds.json'))['aggregates'])"
