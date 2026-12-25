结论：I2 当前不可行（环境阻塞）；本地无 reranker 权重、无 torch/transformers/ONNX/FAISS，按 §1 停止，未下载/安装。
环境：22 vCPU（Ultra 9 185H）、11 GB RAM、4 GB swap、无 GPU、AVX2 有/AVX512 无；根盘余 894 GB、/mnt/e 余 221 GB。
依赖：torch、transformers、sentence-transformers、onnxruntime、faiss 全 MISSING；~/.cache/huggingface/hub 与 ~/search3_work/models 均不存在。
需批准下载：首选 BAAI/bge-reranker-v2-m3，约 2.3 GB（fp32），Apache-2.0；运行时 torch CPU + transformers 约 2–3 GB。
更小备选：BAAI/bge-reranker-base，约 1.1 GB，MIT；不推荐 cross-encoder/ms-marco-MiniLM-L-6-v2（约 0.09 GB，英文 MS MARCO）。
未做：§2 三档上限与 §3 batch 1/8/32、seq 512 微基准均未运行；按停手规则不猜数、不伪造测量。
明确回答：当前 50 对文档级重排与约 40 对 top-5 文档内段落重排“两者都不做”；原因是无法测量，不是已判不划算。
下一步：批准模型/运行时后，先用 para.sqlite 复核 17 条 miss 的三档上限，再测延迟；届时再二选一。
红线：未改代码/current、未起 8765 全量、未读 queries_test.jsonl、未下载安装任何包。
复跑：~/search3_venv/bin/pip list | grep -Ei 'torch|transformers|sentence|onnx|faiss'; ls ~/.cache/huggingface/hub ~/search3_work/models。
