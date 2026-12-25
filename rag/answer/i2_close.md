结论：I2 不实施；Q/server/index 三元组不动，不下载/安装模型或运行时。
T0：去重前 17/17；近重复去重后 14/17；/ask 引用约束下 1/17。
top-50 段落命中（T1∩T0 去重后）：14/17；T1 raw top30/50/80 = 14/16/16，∩T0 = 12/14/14。
/ask 可引用（cap=2、最多 5 条、近重复去重与邻段合并后）：1/17。
T2 top-5 文档段落含 gold：6/17；T3 oracle：3/17，可兑现 2/17。
算力 40 对 seq512：22M 2.84 s、278M 35.94 s、568M 73.44 s（316.8 GFLOPS 估算，乐观上限）。
结论：11 GB CPU-only 与 /ask 引用约束双重限制，神经精排不实施。
复跑：~/search3_venv/bin/python -B -c "import json;print(json.load(open('rag/answer/i2_upper_bounds.json'))['aggregates'])"
