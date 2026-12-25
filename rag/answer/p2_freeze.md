# 第二阶段评测集冻结声明

- 状态：`FROZEN`（2026-11-29）；已确认并作为 I0 基线用于 I1–I3，后续不再改写。文件内容与 SHA 均保持冻结。
- 文件：`rag/answer/p2_evalset.jsonl`
- SHA256：`a759ec2d337abde063f861a79b1a625d6b76e541c67b49a19b214c18b613a83c`
- 规模：100 条 = 80 可答 + 20 应拒答；五类各 20 条。
- gold：80 条可答均至少 1 个 `para_id`；共 86 个去重 gold 段落。
- 审计证据：`rag/answer/p2_evalset_audit.json`，SHA256 `1c7d29c4646076bb6875f0db9d1d427ec7a06f0b6d004eb7546afc273ad02e13`。
- 构建脚本：`rag/answer/p2_build_evalset.py`，SHA256 `9b2e68ebb7e0fce415d3528e9911e53f55702971038fd2c5a8b09781aead2a20`。
- 复跑：`~/search3_venv/bin/python -B rag/answer/p2_build_evalset.py`
- 约束：不覆盖 `queries_dev.jsonl`；不读取 test；不新增 SHA256SUMS；不写 `rag/current/`。
- 变更规则：任何修订另建 `p2_evalset_v2.jsonl` 与新的冻结声明，不回改本文件。

