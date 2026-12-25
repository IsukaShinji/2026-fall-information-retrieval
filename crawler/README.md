# 校园爬虫（作业 1）

抓取 `*.ruc.edu.cn`，保存 URL、标题、内容（gzip）和链接结构（供 PageRank），
并导出交付物 `(url, title)` CSV。作业要求见 `作业要求/课程要求.md`；
设计依据与实测记录见 `项目文档/全过程记录/01-爬虫前准备.md`（§16/§17/§18）与 `项目文档/全过程记录/02-爬虫实现与首轮抓取.md` §25。

## 文件

| 文件 | 作用（中文名） |
| --- | --- |
| `config.py` | 配置：全部可调参数（并发、礼貌性、上限、UA、版本号） |
| `urlnorm.py` | URL 规范化：URL 身份的唯一来源（确定性纯函数） |
| `charset_util.py` | 编码判定：BOM → HTTP 头 → meta → chardet → 兜底 |
| `extract.py` | 抽取：标题（title/og:title/h1）+ 链接与锚文本 |
| `store.py` | 存储层：SQLite 的 URL 身份、页面、边、主机状态；批量事务提交 |
| `frontier.py` | 待抓队列：优先级 + 每主机一条队列 + 主机可访问时间（Mercator 简化版） |
| `crawler.py` | 抓取主引擎：线程池、robots、重试与熔断、断点续爬、进度统计 |
| `pagerank.py` | PageRank：重定向折叠 + 悬挂处理 + numpy 幂迭代（Brin98 原始公式） |
| `fastdata.py` | 主库放哪块盘：把 SQLite 挪到 ext4(/tmp) 上跑，绕开 E: 盘（9p）的写延迟（见笔记 §27） |
| `run.py` | 命令行入口（唯一入口） |

> 命名约定：目录与文件名一律 ASCII 英文，免得打包解压和跨平台工具链出现乱码；
> 中文说明就靠上面这张表和各文件首行的 docstring。

## 用法

```bash
# 1) 全量抓取（推荐用统一入口；断点续爬是默认行为）
bash 工具/run_full_crawl.sh 32 0 /tmp/crawl_full.log 10800 bg
#   参数：[workers] [max_pages] [log] [max_seconds] [fg|bg]

# 2) 小样试跑（先看编码和标题对不对，再全量）
python -m crawler.run --seeds crawler/seeds.txt --workers 16 --max-pages 200

# 3) 正式抓取（可随时 Ctrl-C；重跑同一条命令即从断点继续）
python -m crawler.run --seeds crawler/seeds.txt --ta-list ta.txt

# 3b) 助教 JSON 清单补抓；--requeue-seeds 只把尚未完成的种子重新置回 pending
python -m crawler.run --seeds crawler/seeds_ta_missing_20261021_remaining.txt \
  --ta-list crawler/seeds_ta_missing_20261021_remaining.txt --requeue-seeds --workers 64

# 3c) 定向补链：只处理显式种子，不装载其他 pending，也不把新发现链接入队
python -m crawler.run --seeds crawler/data/link_graph_refetch_remaining_20261022.txt \
  --seeds-only --requeue-seeds --no-fast-switch --workers 32

# 4) 交付物与自检
python -m crawler.run --export data/pages.csv                     # 交付物
python -m crawler.run --export data/pages.csv --with-aliases      # 交作业保险：追加重定向源 URL
python -m crawler.run --map data/url_map.csv        # URL -> 本地 HTML 对照表（找文件用）

# 5) 收尾：把跑在 /tmp 上的主库搬回仓库目录（交作业/进 git 前跑一次）
python 工具/restore_data_from_fast.py
python3 工具/audit_ta_coverage.py --json 作业要求/作业1爬虫要求/ruc_urls2026.json \
  --done-csv data/pages_with_aliases.csv --done-csv data/backfill_pages_with_aliases.csv \
  --out data/coverage_ta2026.csv
python -m crawler.run --stats

# 5) PageRank（站内图；重定向折叠 + 悬挂节点标准处理）
#    先出四列全量版，再按作业 1 的 pages.csv 裁出作业 3 的两列交付物
python -m crawler.run --pagerank --pagerank-out data/pagerank_full.csv
python 工具/make_pagerank_deliver.py     # → crawler/data/pagerank.csv（url,pagerank，711,025 行）
```

> `crawler/seeds.txt`（**2026-10-15 从仓库根目录移入本目录**，§83）现有 **381 行 / 377 个唯一主机**
> （2026-09-28 实测；最初起草时是 375 个 = 库内当时 350 个主机 + 外部侦察补出的 25 个孤岛站）。
> 同目录还有 `seeds_more.txt`（679 条）与 `待人工核验host.txt`（已清盘的留档，§63）；`进度看板.md` 也在这里。
> 种子只是"给每条 URL 一张入场券"：已抓过/已入队的不会再入队，所以可以放心反复跑。

### 2026-10-21 助教清单补抓补充

- `--seeds` / `--ta-list` 现在都支持 `.json` URL 清单（数组，或 `{urls: [...]}` / `{data: [...]}`）。
- `--requeue-seeds`：把种子里 `state != done` 的 URL 置回 `pending`；已完成的不重抓，适合停机后继续。
- `工具/audit_ta_coverage.py`：直接拿交付 CSV 与助教 JSON 比对，不依赖 SQLite；输出
  `ta_url,canon,match,hit` 四列（strict / scheme / slash / missing），有缺失时返回码为 2。
- `config.SKIP_URL_PATTERNS` 已移除对 `advancedSearchResult.do` 的误拦：实测它返回 200 的正常检索页。
- `HOST_CONCURRENCY_OVERRIDE` 只对 `rdcy/rkyj/g/peixun/www.imi/www.law/law/cjjc/wenku`
  九站临时放宽到每主机 4 个在飞请求；其他主机仍为 1。**这是补抓专用，不是长期礼貌策略。**
- 最终补抓口径：助教清单宽松覆盖 **99.95%（752,973 / 753,315）**，余下 342 条均为失败/跳过。
  12:53 又对 342 条逐条现场 GET：55 条表面 200 HTML，但全部是登录页/文库列表/错误页，没有目标正文，
  因此不回填、覆盖率不变；明细见项目根目录 `待验证URL清单_342条_20261022.csv`。详见 `项目文档/主要结果.md` §9.2。

**覆盖率报告怎么看**（以下指旧的 `crawler.run --coverage` 六列输出：`ta_url,canon,state,http_code,match,hit`；
2026-10-21 本轮改用四列的 `工具/audit_ta_coverage.py`，字段为 `ta_url,canon,match,hit`，匹配口径相同）：

- `match=strict` 原样命中；`scheme` 是 http/https 互换后命中；`slash` 是末尾斜杠增删后命中。
  ruc 站内同一页常只有一种写法（随机抽 50 页，43 页只有一个 scheme），助教集合写另一种写法
  不该算"没抓到"，所以两种口径分开报，不混成一个数字。
- `hit=1` 表示最终 `state=done`（内容在库里）；`state=failed` 的是死链（作业说明可以不管）；
  `state=missing` 才是真的没有这条 URL。
- 实测自检（500 条随机真题 + 200 条人为变体）：strict 87.0%，放宽后 98.6%，
  未命中的 10 条全是变体脚本把斜杠加进了查询串、本来就等于另一个 URL。

## 关键行为

- **断点续爬**：默认。重启时把上次遗留的 `in_progress` 归位为 `pending`，
  主机访问间隔一并恢复，不会重启后猛冲同一主机。
- **礼貌性**：每主机同时只有一个请求；间隔 = `min(max(0.1s, robots 下限, 0.5 × 该主机平均耗时)
  × 大站降速系数, 5s)`，大站降速系数 = `1 + min(该主机已抓页数 / 2000, 2.0)`；
  429/503 额外退避 30s；主机连续失败 5 次熔断 5 分钟。
- **鲁棒性**：连接 5s / 读取 10s 超时；5xx 与超时退避重试（最多 3 次）；
  连续失败 5 次的主机熔断 5 分钟；单页上限 5MB；worker 内异常不退出。
- **去重**：URL 身份 = 规范化 URL + 唯一索引；内容按 sha1 落盘（天然去重）；
  重抓时先删旧边再写新边，边不会重复累积。
- **一条边的定义**：`(src, dst)` 聚合成一行，`n` 是出现次数，`anchor` 最多留 3 个去重锚文本。
- **跳转壳页**：`<script>location.href=...` 与 `<meta http-equiv=refresh>` 的目标会当成一条边记录
  （很多站点根目录只是个跳转壳，不记这条边整站导航就断了）；锚文本里的图标字体私用区字符会清掉。
- **只存 HTML 本身**：图片不下载（只留 `<img src>` 引用），表格原样保留在 HTML 里 ——
  作业 2 抽正文时按行列展开即可，改抽取规则不用重爬。PDF 等附件只记 URL + 类型（`ctype:*`）。
- **HTML 直接存 `.html` 不压缩**（双击就能看，方便核对抓到什么）；想要压缩改 `config.COMPRESS_HTML`。
- **爬虫陷阱防线**：深度 >12 / URL >400 字符 / 查询参数 >5 个的链接只记边不入队。
  ⚠ **注意**：早期"实测该域没有真陷阱"的判断是**错的** —— 深度 >12 实际误挡了 **13,749 条真页面**
  （HTTP 200、1,258–3,589 汉字），已在 §41.13/§45.1 补抓回 11,676 条。`MAX_DEPTH` 现仍为 12，
  这是**已知的、有意的取舍**，不是"没有代价"。
- **性能**：每页的出链注册走批量 `ensure_urls`（2~3 条 SQL 而不是几十条），主机状态也是批量落库；
  线程数实测拐点在 **32**（8→12 页/s、32→28.6、48→26.6、64→27.9），照抄更多线程没有收益。
  依据与实测数据见 `项目文档/全过程记录/02-爬虫实现与首轮抓取.md` §26。
- **PageRank 口径**：只算站内图（`link` 表），`n` 不当权重，站外链接不参与；
  重定向先用并查集/路径压缩折到代表节点（别名与代表同分），悬挂节点的 PR 均分给全体；
  公式 `PR(A) = (1-d) + d·Σ PR(Ti)/C(Ti)`，d=0.85（Brin98 原文），该写法下 `ΣPR = 代表节点数`。
- **官方交付 CSV**：UTF-8-BOM、`url,title`、标题已折叠空白并剔除图标字符；重定向源默认不导出，
  用 `--with-aliases` 补上（助教集合写老 URL 时的保险）。跳转壳页沿用目标页标题。
- **标题三档**（原始 → 兜底 → 留空，绝不编造）：① 原样 `page.title`；② 兜底链
  `og:title` → `h1` → 入链锚文本，只在原标题为空 / 站点名 / 软 404 时才启用；③ 仍无则留空。
  兜底有两道闸门：候选是原标题的子串时弃用（"通知公告" 不该替换 "通知公告_中国人民大学公共管理学院"）；
  同一 host 上同一个兜底标题被选中 >50 次判定为导航/模板文本
  （实测期刊站锚文本 "可视化 0" 在 `jjll` 上重复 2340 次，而 `econ` 真正有效的兜底标题最多重复 15 次，
  阈值 50 把两者干净分开）。**软 404 页不做兜底**：保留 "HTTP404 无法找到页面"，让它们在
  `pages.csv` 里一眼可辨；它们本来就不进 `pages_index.csv`。
- **改了抽取逻辑就 +1 `FETCHER_VERSION`**，之后 `--recrawl-version <新号>` 只重抓旧逻辑抓的页，不用全量重来。
- **助教 URL 集合会直接入队**（最高优先级），不只是当覆盖率的对照表 —— 否则孤岛页永远抓不到。
  （2026-10-09 §81：该集合是**事后**由全体同学提交的 URL 汇总生成的、供**后续评测**"应尽量包含"的列表，
  **不是作业 1 的覆盖率指标**；这里保留的是"拿到清单后能直接入队"的能力。）

## 数据库

单文件 `data/crawl.sqlite`（WAL）：`url` / `page` / `link` / `link_ext` / `host_state` / `run`。
**⚠ 2026-10-22 23:49 断点：工作库 696,894 done / 28,513,275 link，仍有 34,720 条定向补链；
旧库已损坏，当前 `pagerank.csv` 仍是旧语料结果，不能直接按工作库重算。详见 `data/README_数据说明.md`。**
另有 `pagerank`（url_id / pr / indeg / outdeg）由 `--pagerank` 写入 ——
**2026-10-16 已算（作业 3）**：947,419 行，ΣPR(代表)=938,833=代表节点数，见 `data/README_数据说明.md`。

> 与笔记 §17 的差异：原计划图与状态分两个库，但 SQLite 在 WAL 模式下**不保证跨 ATTACH 库的
> 原子提交**，分库就拿不到"一页 + 其出边 + 状态同一事务"这条性质，因此改为单库。
> 需要拆时把 `link`/`link_ext` 导出成独立文件即可。

## 主库放在哪块盘（性能，2026-09-25）

本项目工作区在 WSL 的 `/mnt/e`（**9p** 挂载），SQLite 在那上面的写延迟是 ext4 的 **43 倍**
（同一份 315MB 库、同一段写库代码、32 线程纯写库：ext4 739 页/s vs 9p 17 页/s，实测见笔记 §27），
而抓取每页要写几十条语句 —— 现场 17 页/s 的瓶颈就全在这里。

约定：

- **抓取期间主库放 `/tmp`**（ext4，落盘真实、不是 tmpfs）：`crawler/data/crawl.sqlite` 变成
  指向 `/tmp/ruc_crawl_data/crawl.sqlite` 的**符号链接**；SQLite 会顺着链接把 `-wal`/`-shm`
  也建在 `/tmp`（已实测）。对代码零侵入：所有路径照旧写 `data/crawl.sqlite`。
- 开关 = 标记文件 `crawler/.fast_data`（内容可写别的快速目录）。**没有这个文件就完全按老样子跑**。
- `run.py` 每次启动自动完成切换（幂等）；`/tmp` 被清过会从 `.slow_backup` 自动恢复。
- **收尾**：`python3 工具/restore_data_from_fast.py`（搬回仓库目录，顺带删掉保险副本；
  `--disable-fast` 可同时关掉自动切换）。
- HTML 与交付 CSV 一直留在仓库目录：9p 上写 HTML 实测 292 文件/s，不是瓶颈，
  搬来搬去反而让交付物依赖 `/tmp`。

## 抓取入口与质量抽检

- 统一入口：`bash 工具/run_full_crawl.sh [workers] [max_pages] [log] [max_seconds] [fg|bg] [finalize]`
  - 第 6 参数传 `finalize`：抓取结束后自动跑 `工具/finalize_crawl.py`（导出 CSV + PageRank + 报告 + 把库搬回仓库）。
    ⚠ 实测**不可靠**：抓取进程退出后外层包装进程会被运行环境回收（日志里 `crawl exit=` 根本不出现）。
    所以收工后**必须显式补一次** `python3 工具/finalize_crawl.py --elapsed-hours <总小时数>` 并核对产物。
  - `[fg|bg]` 传 `watch`：不抓取，只起后台循环，每 5 分钟把「进度行 + 抽检结果」追加到 `<log>.quality`。
    该后台循环只有在**被保持打开的前台会话**里启动才活得下来（见笔记 §30.2）。
- 落盘质量抽检（可边抓边跑）：`python3 工具/quality_probe.py [--minutes 15] [--sample 300]`
  核对文件存在/非空/字节数与 DB 一致、抽样重算 sha1、按记录 charset 重解的 U+FFFD 与空标题、
  出边数、`content_path` 是否落在 `/tmp`（搬库后应为 0）。
- `USER_AGENT` 里的联系方式已填真实邮箱（2026-09-25）。

## 尚未实现（后续按需补）

- **近重复检测已在 `工具/near_dup.py` 落地**（k=4 字符-gram → bottom-k MinHash sketch=128 →
  16 bands × 8 rows 的 LSH 分带 → τ=0.8，实测见笔记 §38）。
  ⚠ **下面这段结果基于 2026-09-26 的旧语料（302,131 份）**；之后三轮补抓把语料加到 **353,732 份**，
  `content_fp`/`near_dup` **尚未补算（缺 224,108 份）**，属作业 2。旧产物 CSV 已改名 `*.stale-20260926.*`。
  302,131 份唯一内容里
  **16,554 组近重复、覆盖 75,104 份内容 / 81,655 条 URL（23.2%）**，其中与代表页直接相似（J≥τ）的
  严格成员 56,081 份。产物是新表 `content_fp` / `near_dup` 与 `data/near_dup_groups.csv`（09-26 那版已冻结到
  `data/backup/near_dup_groups.stale-20260926.csv`），不删任何原始数据。
  ⚠ **去重前必须过"同标题守卫"**：模板页会把不同文章并进一组（最大一组 4,598 份内容里有 4,568 个
  不同标题，全是学报的不同文章）。`near_dup.same_title` = 与代表页归一化标题是否相同，
  安全用法 **`same_title=1 且 jaccard_exact>=τ`**（对 `pages_index` 可安全删 14,548 条；
  盲目按组去重会删 49,547 条，其中 33,309 条是不同文章 —— 见笔记 §39.1）。
  `jaccard` 是 sketch 估计（标准差 ≈0.03，9.5% 的成员会在阈值两侧翻面），
  **判定请用 `jaccard_exact`**（`--exact` 对进组的 7.5 万份精确重算，缓存到 /tmp，重跑 0.1 分钟）。
  改法可选：`工具/near_dup.py --workers 32 --exact`（指纹与精确 J 都缓存在 /tmp，可断点续跑）。
  ⚠ 期刊站摘要页模板噪声很重（`xuebao` 摘要页可见文本 1,974 字但汉字仅 362），不同文章 J 能到 0.86~0.91，
  **作业 2 建索引前必须先去模板/抽正文**（§38.5）。
- PDF / Office 文档只记 URL 不抓正文（`ctype:*` 跳过）；要入索引得另做抽取。
- 独立 DNS 解析器：先靠连接复用摊销；若埋点显示 DNS 占比高再加线程池解析器。
- 站外链接只按 host 计数入库（`link_ext`），不建节点。
- 大图（百万节点 / 千万边）的 PageRank 已用 numpy 做到每轮一次 `bincount`，2 万节点实测 0.2s；
  真正的瓶颈会回到 `link` 表的读取与内存。

> **`run` 表**里可能有几行 `finished_ts` 为空（如 run 18/19/20）——那是被中断的运行留痕，
> **不代表还有进程在跑**。确认进程用 `ps -eo pid,etimes,args | grep crawler`（沙箱里 `ps` 看不到宿主进程，要提权）。
