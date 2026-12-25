结论：I3 推荐 C3（单机制、零损失），/ask 可引用 gold 53→54（仅 p2-075）；不改 current。
归因：17 para_miss = rank>5 12、cap2 1、near_dedup 1、邻段可见 2、可直接引用 1、max5 0。
另 7 误拒 = rank>5 5、cap2 1、near_dedup 1；两组 6 重叠，合计 24 行/18 唯一 qid。
顶栏边界：top-50 段落命中 14/17；/ask 可引用仅 1/17；两者分列，不合并。
17 条里 I2 全池近重复标记 3 条不等于 /ask 实杀；p2-063/p2-069 实为 rank>5，p2-051 才是 near_dedup。
C1 cap=3：17 净 +1（p2-027）、7 误拒净 +1、四类 -1/+1/0/0；损失 p2-013，总数仍 53。
C2 cap=4：同 C1 的净增，但离线 top-5 丢 p2-013,p2-066（2 条）→ 淘汰。
C3 非镜像：17 净 0、7 误拒净 +1、四类 0/0/0/+1；损失 0，总数 54。
C4 cap=3+非镜像：17 净 +1、7 误拒净 +2，四类 -1/+1/0/+1；损失 p2-013，总数 54；双机制不优先。
ORACLE 保留 gold 可到 62/80、无损失，但不可实施，仅单列；max5_truncated 实测 0。
复跑：~/search3_venv/bin/python -B -c "import json;d=json.load(open('rag/answer/i3_diagnosis.json'));print(d['attribution_counts'],{k:v['direct_citable_count'] for k,v in d['counterfactuals'].items()})"
