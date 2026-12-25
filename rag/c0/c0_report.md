# C0 切块与检索试点报告

- 页面样本：400（gold 18 / 边界 20 / 随机 362）；段落 2833；max_len 1996；empty 0；offset_mismatch 0
- 段落长度：P50 252 / P90 399 / P95 600；>400 字 278/2833；>600 字 103
- 边界样本：20/20 PASS；表格断裂 0；列表断裂 0
- dev answerable：18 条；doc recall@50 = 17/18 (94.44%)
- 要点级切块覆盖：48/51（extraction_loss 1 / chunk_boundary 2）
- 查询级切块覆盖（gold 文档内至少 1 个要点被单段覆盖）：17/17
- gold 文档内 top-5 命中：14/17
- 全局 top-5（文档池，≤2 段/文档）：hit_any@5 = 12/17；hit_all@5 = 10/18
- 失败分类（全局 top-5）：{"ranking": 5, "retrieval_miss": 1}
- α=0.2 参考：doc recall@50 = 17/18；hit_any@5 = 12/18
- 口径：段落 BM25 k1=1.2/b=0.3 + 文档级 BM25 先验（doc→para 两阶段）；同文档 ≤2 段；要点按 NFKC+去空白后子串匹配；C0 偏移相对 doc_text。
- 判定：切块层 17/17 覆盖；全局 hit_any@5 = 12/17，未达 100% → 按原文口径 C0 不通过，不自动进入 C1。
- 差距来源：{"ranking": 5, "retrieval_miss": 1}；qid {"ranking": ["dev-004", "dev-011", "dev-013", "dev-014", "dev-017"], "retrieval_miss": ["dev-018"]}；均为段落排序，不是抽取丢失或切块断裂。
- 重跑：`cd ~/search3_work/rag/c0 && ~/search3_venv/bin/python c0_build.py --total 400 && ~/search3_venv/bin/python c0_eval.py`