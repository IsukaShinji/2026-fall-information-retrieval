# H19 H18 无回归验证与收工
结论：H18 无回归；完整 query answered/5 citations/3 claims，短 query 漂移已定位为输入导致；文档/哈希/收工完成。
- 完整 query：answered、5 citations、3 claims；judge 无 unsupported_claim。
- 短 query：answered、5 citations、8 claims；第 3–5 条为清史研究所页面，记录“短 query 缺意图时召回漂移”。
- 无正文页：`/archive?sha1=c3d81c82…` 200 HTML、1365 B、含“该页原站无可提取正文”；未用“清史国际”搜索。
- 文档/直链：MANIFEST 改 H18（server `0eb9227b…`、index `c4b78368…`）；H19 来源卡去掉 `&url=`，index 更新为 `7162d14a…`；EVIDENCE/README/SUBMIT/数据卡补 H17/H18 与 `51` 份 `463` 条。
- 哈希/清理：h15/h16/h19 清单补齐；全仓 `54` 份 `479` 条有效、`479/479`；`__pycache__` 0。
- 最终回归：h14 同款 + h13_demo8 在 `0eb9227b` 上：dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、h7_3 `29/29`+`6/6`、demo `8/8`。
- current：6/6；server `0eb9227b…` 双份一致、index `7162d14a…` 双份一致。
- 收工：8765/8766 已停、无监听；`sync` 已执行；三库 mtime 保持 11-14 19:47 / 11-20 23:10 / 11-24 13:43；WSL 可关。
- 复现：`python3 rag/h19/h19_query_compare.py`；`~/search3_venv/bin/python rag/h19/h19_regress.py`；`~/search3_venv/bin/python rag/h19/h19_demo8.py`。
- 证据：`h19_query_compare.json`、`h19_regress.json`、`demo_final.json`、`rag/h19/SHA256SUMS`。
