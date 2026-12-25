# `工具/` 脚本索引

抓取入口是 `run_full_crawl.sh`，收尾链是 `finalize_round10.sh`；其余都是按需调用的单点工具。
脚本一律：**只增不删数据**、**自己在开头 unset 代理变量**、长任务用 `setsid nohup`、**不给 `timeout`**。

## 1. 一次完整的抓取 + 收尾

```bash
bash 工具/run_full_crawl.sh 32 0 /tmp/crawl.log 10800 bg      # 后台抓（断点续爬，再跑一次即续）
bash 工具/finalize_round10.sh                                  # 收尾八步（见脚本内注释）
python3 工具/audit_data_full.py --quick                        # 终检（约 18 分钟；不加 --quick 会多跑磁盘字节对照）
python3 -m crawler.smoke_test                                  # 61 项自检
```

**种子**：`crawler/seeds.txt`（377 个主机根）+ `crawler/seeds_more.txt`（679 条，含 16 个链接到不了的孤岛主机）都由
`run_full_crawl.sh` 带上；`ensure_url` 是 `ON CONFLICT DO NOTHING`，所以已抓/已跳过的不可能被重抓。
注意：**种子不会让已 `done` 的页重新抓**，要重抓枢纽页得先手动把状态改回 `pending`。

## 2. 脚本清单

> 区分：下表中的 `make_pagerank_deliver.py` 属于**历史 PageRank 作业**的交付脚本；平台上的**作业 3（搜索引擎构建）**脚本全部归档在 `工具/search3/`，见 `工具/search3/README.md`。

| 脚本 | 用途 | 状态 |
| --- | --- | --- |
| `run_full_crawl.sh` | **抓取统一入口**（workers/max_pages/日志/时长/前台后台/自动收尾/监视） | 常用 |
| `finalize_round10.sh` | **当前收尾链**：补扫 → 标题兜底 → 重导 CSV → 刷对照 → **审计（趁库还在 ext4，39.9s）** → 搬库 → smoke → 备份瘦身。2026-10-04 把审计提到搬库**之前**（原来在 9p 上要 ~32min），步骤号同步改成 x/8 | 常用 |
| `finalize_crawl.py` | 老的收尾实现（导出 + PageRank + 报告 + 搬库），`--skip-pagerank --skip-export` 单跑搬库。收尾第 3 步 2026-10-16 起写 **`pagerank_full.csv`（四列全量）** 并追加 `make_pagerank_deliver.py` —— 原来那条会覆盖两列交付物 | 常用 |
| `restore_data_from_fast.py` | 把快速盘（/tmp）上的主库搬回仓库；`--disable-fast` 可关掉快盘模式 | 常用 |
| `audit_data_full.py` | **终检**：引用完整性 / 状态一致 / URL 卫生 / **D 段 PageRank 恒等式（2026-10-16 加）** / 出边重解析 / **J 段标题归属抽样** / 磁盘字节对照（`--quick` 跳过最后一项） | 常用 |
| `audit_ta_coverage.py` | **助教清单覆盖审计**：直接读 `ruc_urls2026.json` + 多份交付 CSV，按 strict/http↔https/尾斜杠匹配并输出逐条明细；不依赖 SQLite，有缺失返回码 2。2026-10-21 加 | 常用 |
| `probe_ta_missing.py` | **未命中 URL 现场探针**：只读 GET 342 条缺口，绕过代理、启用校园 DNS、按 host 限速；区分 HTTP 错误、空响应、非 HTML，以及跳登录页但表面 200 的情况。2026-10-22 加 | 备用 |
| `io_util.py` | 读文件后 `posix_fadvise(DONTNEED)` 丢 9p 页缓存（免 sudo）+ `mem_available_mb()`；被 `scan_pages`/`fix_cms_titles`/`audit` 复用 | 常用 |
| `apply_page_meta.py` | **重导交付 CSV 的唯一正确入口**（带 CMS 标题兜底；`crawler.run --export` 会冲掉兜底标题）。**低内存版**：`mmap_size=0` / `cache_size=64MB` / `temp_store=FILE` / 全程流式，**别改回**。`--db` / `--out` 可指向 `/tmp` 的 ext4 副本（9p 上随机读会拖死宿主机，见 §68.2/§68.3） | 常用 |
| `scan_pages.py` | 本地重扫已抓 HTML → 写 `page_meta`（不重爬） | 常用 |
| `fix_cms_titles.py` | 从 CMS 模板元素补标题 → `page_cms_title`；增 `--refresh` / `--id-range A B` / `--chunk` / `--min-mem-mb`（内存熔断） | 常用 |
| `prune_backups.py` | 历史快照只留 1 个（`--dry-run` 先看；`PROTECT_RE` 保护带 `in_degree0` 的文件名——事故证据已于 §75 删除，规则保留） | 常用 |
| `requeue_retry.py` | 把"有 URL 没内容"的挂回 pending（A 类可重试失败 + B 类零成功主机） | 补抓 |
| `pull_pending.py` | 补抓尾巴的专用驱动（绕开 frontier 冷却；**不是另一个爬虫**） | 补抓 |
| `drain_loop.sh` | 反复拉 pending 直到归零的轮询壳 | 补抓 |
| `freshness_probe.py` | **新鲜度探针**：只读实抓若干枢纽页，算"库外还有多少没抓的 URL"（NEW / KNOWN_UNDONE / known），只写 /tmp 绝不写库 | 补抓 |
> 用法与踩坑见 `项目文档/全过程记录/04-第二轮深挖与爬虫收口.md` §72：`--out/--json` **默认写 /tmp，下一次探针会覆盖上一次的清单**；要留档就显式指到仓库或跑完立刻拷走。
> 典型用法：`--top 12`（枢纽页，通常 0 新）→ `--top 2 --extra <20 个最大 host 首页>` → 把新 URL 清单当 `--extra` 再探一跳（新 0 即探尽）。
| `rescue_depth.py` | 把被永久标 `skipped` 的深度/长度/参数闸误杀 URL 放回队列 | 备用 |
| `watch_quality.sh` + `quality_probe.py` | 抓取期质量监视（每 5 分钟：进度行 + HTML 落盘抽检） | 备用 |
| `campus_dns.py` + `campus_hosts.tsv` | 把校园站强制解析到内网 IP（socket 层，不动 /etc/hosts） | 备用 |
| `refix_charsets.py` | 用当前判定链本地重解编码，修乱码标题（不重爬） | 备用 |
| `near_dup.py` | 近重复检测（k-shingle + MinHash + LSH），作业 2 用 | 备用 |
| `make_pagerank_deliver.py` | **作业 3 交付物生成**：`pagerank` 表 + `pages.csv` → `crawler/data/pagerank.csv`（两列，顺序=pages.csv，自带三项自查）。2026-10-16 加 | 常用 |
| `audit_global_pagerank_inputs.py` | **全局 PageRank 输入审计（只读）**：核对旧成功页的 URL→HTML 映射、当前库链接图、旧重定向别名缺口；输出缺失出链清单与 JSON 快照。2026-10-22 加 | 常用 |
| `ingest_verified_pages.py` | 只抓 WorkBuddy 确认有正文的 6 条，按正文嗅探接受伪装成 octet-stream 的 HTML；保存原文、标题和出链。2026-10-22 加 | 本轮 |
| `rebuild_links_from_local_html.py` | 流式读 `pages_index.csv`，多进程解析本地 HTML，补齐当前库缺的出链；可断点续跑。2026-10-22 加 | 本轮 |
| `register_graph_only_urls.py` | 把只用于图计算的 URL 登记为 skipped 节点，不联网、不建 page 行。2026-10-22 加 | 本轮 |
| `pagerank_external_probe.py` | 实测"排除站外链接"对 PageRank 的影响（只读） | 备用 |
| `refresh_dashboard.py` | 刷新 `crawler/进度看板.md`（URL 状态 / 页面分类 / 主机覆盖 / 交付物 / **§5b PageRank**，只读主库，80~160s。2026-10-16 加 PageRank 段，注意查询必须在 `conn.close()` **之前**） | 常用 |
| `pdf_to_kb.py` | 课程 PDF / `课件/*.pptx` → 逐页文本缓存（`课件+材料知识库/`），供 grep 定位后精读 | 知识库 |
| `auto_full_crawl.py` | 无人值守多轮抓取；**被 `finalize_crawl.py` import，不能挪走** | 底层依赖 |
| `round10.sh` | 第十轮补抓的启动壳 | 本轮 |
| `archive/` | 历史轮次的一次性脚本：`round9.sh`、`finalize_round6.sh`、`turbo_crawl.py`（放宽礼貌参数的加速档）、`merge_fast_html.py` | 归档 |
| `search3/` | **作业 3 专用脚本归档**（语料覆盖 / manifest / pilot / FTS5 / 查询 / 调参与 LTR / 提交校验，33 个 `.py`）；索引见 `工具/search3/README.md` | 归档 |

## 3. 踩过的雷（别重犯）

- 代理：`~/.bashrc` 里的代理块默认关闭（`PROXY_ON=0`）。脚本自己 `unset *_proxy` + `no_proxy='*'`。
- 沙箱：在沙箱里跑爬虫 = 全量 `ProxyError` 并污染 `pending`，**必须提权**。
- 9p（E: 盘）慢且偶发坏读：`du -sh` 别用；`database disk image is malformed` 多为假报，重试即可
  （`pragma quick_check` 才是真判据）。
- 单写者：同一个库同时只允许一个写进程（`crawler/data/crawl.sqlite.writer.lock` 用 `flock`，
  进程退出由内核释放，**残留的锁文件不会卡住下次启动**）。
- `run_full_crawl.sh` 的 `finalize` 自动串接**不可靠**，收工后手动跑收尾链并核对产物。
- **`audit_data_full.py --quick` 会跳过 E 段（磁盘字节对照）**：`--quick` 只能证明"库内自洽"，
  证明不了"库与磁盘一致"。报"数据完好"必须注明跑的是哪个版本。全量版约 **32 分钟**（2026-09-29 实测 1,919s）。

- **并发池必须把主键随结果一起返回**：`imap_unordered` 是乱序的，按"提交顺序下标"回填 = 标题张冠李戴
  （2026-10-04，约 3 万条，`fix_cms_titles.py`，见 `项目文档/全过程记录/04-第二轮深挖与爬虫收口.md` §67）。修法用 `(url_id, title)` 返回值，
  **不要**改回保序的 `imap`（会阻塞线程池）。已用 `audit_data_full.py` **J 段**永久看守。
- **9p 页缓存算进 WSL 内存**：读 52 万份 HTML / 2.8GB 库会把 VM 内存吃满、拖死宿主机上的 VS Code。
  所有读 HTML 的脚本走 `io_util.read_bytes/read_text`；大批量脚本要有 `--min-mem-mb` 熔断。
  实测空闲 `MemAvailable` ≈ 9.5~11GB 属正常（不是泄漏），任务管理器里那个 `vmmem` 才是元凶。
- **日志 / 备份不要放 `/tmp`**：WSL 一重启就清空（等于没留档）。统一放仓库 `crawler/data/logs/`。

- **减法式重写要对拍数字**：把 `defaultdict(Counter)` 换成 SQL 聚合时，`dominant = {h: t for h, (_t, _c) in ...}`
  里的 `t` 会**泄漏**成循环残留值 —— 232 个 host 全指向同一个标题，`generic_title` 静默从 28.4 万掉到 12.5 万
  （§68.1）。所以收尾脚本要加"荒唐值守卫"（如"不同标题只有 1 种就直接退出"）。
- **9p 上长任务几乎都是 SQL 计划问题**：先用 `EXPLAIN QUERY PLAN` 看是不是"扫索引 + 回表"。
  `/proc/vmstat` 的 `pgpgin` 对 9p **不计账**，别拿它判 I/O。重活建议整库 `backup()` 到 `/tmp` 再跑（§68.3）。
- **VS Code 会崩，别把锅甩给内存**：`crawler/data/html` 有 52.6 万份文件，工作区又在 9p 上；
  VS Code 的文件监视器/搜索索引扫它会让 node 服务 **SIGABRT**（`dmesg` 里 `CaptureCrash … signal: 6`，port 50005），
  表现就是"整个 VS Code 卡死"。已用 `.vscode/settings.json` 把 `crawler/data/**` 排除出 watcher/search。
  **重活一律在 /tmp 做，只把成品拷回仓库**（§68.7）。
- **`quick_check` 在 9p 上报 `unable to get the page` 先当瞬时读失败**：判据是"定点重读同一批页 + 整份复制到 ext4 再查"（§68.6）。
- **审计在 9p 上要 ~32 分钟，在 `/tmp` 副本上只要 33 秒**：`python3 工具/audit_data_full.py --quick --db /tmp/fastmeta/crawl.sqlite`
  （E 段磁盘对照仍会读仓库 HTML，那是内容层的事，不受影响）。
