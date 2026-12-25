# H38-C3 报告：splitter 零丢失与版本收口
结论：splitter 层零内容丢失；dev-017 的 7/11 claims 差异归因生成层波动，不是切分。
隔离：dev-017 的 11-claim 原文，旧规则（含分号）11 条，新规则（分号不断）9 条。
归一化：去掉空白与标点后，sequence 349=349、multiset 相同、字符集相同；content_loss=false，丢失片段 0。
生成波动：同一 query 观测 claims 数 11（H38-B v1）/7（H38-C1 官方）/11（C1 复测）；不为凑数重跑。
c10 原文：对已参加活动的单位，本保障期内新增人员参加活动原则上将在下一保障期本单位续保时统一办理。
c11 原文：本活动保障期为一年，期满续保另办手续。
判定：官方 7 条缺 c10/c11；已有 11 条版本保留，属生成取舍，不是 splitter 丢失。
版本：server VERSION `h38c-20261127`；实际哈希 `b048f3fb…`（`1c6b3d9c…` 为仅 splitter 修复版）。
MANIFEST：第 3/54 行已记 `b048f3fb…`，并保留 `1c6b3d9c…` 沿革；`current/SHA256SUMS` 7/7 OK。
双份：`rag/current/server.py` 与 `~/search3_work/rag/app/server.py` 同哈希 `b048f3fb…`。
回归：dev answered 16/18、support 1.0（沿用 H38-C1 在线证据；C3 仅版本变更，未重跑）。
边界：跨引用分号（事实A[1]；事实B[2]）合并后 partial 仍可能 unsupported，本轮不复杂化。
复跑：`~/search3_venv/bin/python -B rag/answer/h38c_isolation.py`；`(cd rag/current && sha256sum -c SHA256SUMS)`。
