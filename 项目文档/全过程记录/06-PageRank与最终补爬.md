# 全过程记录 06：PageRank与最终补爬

> 覆盖 §89–§93。拆分自原 `项目文档/全过程记录.md`（2026-10-23）；原 `§` 编号和正文保持不变。
> [总索引](./00-总览与索引.md) · [上一阶段](./05-课程材料与作业衔接.md)
> 文中若出现旧路径 `项目文档/全过程记录.md`，按历史原文保留；当前入口见总索引。

<a id="s89"></a>

## §89 PageRank 计算要求下发；执行口径与脚本现状（2026-10-16）

> 平台当前把该作业目录命名为 `作业要求/pagerank计算/`；本节标题和旧正文中的“作业 3”是当时称谓，不代表当前平台编号。

### 89.1 要求原文（`作业要求/pagerank计算/作业3要求.txt`，外部原文只增不改）

- 任务名称：**PageRank 计算**
- 任务要求：**实现 PageRank 算法**，对抓取到的网页之间的**链接结构**进行分析
- 交付：**提交「之前爬虫得到的 URL 集合」中每个 URL 的 PageRank 值**

> 编号史澄清：Week6 课件末页把"爬虫 + PageRank"**打包**成 "Homework 3"，网站**拆成两次**
> （作业 1 = `(URL,title)` CSV；作业 3 = PageRank 值）。**实操以网站为准**，不必强行映射。
> 课件 Week6 正文（转移矩阵四步构造 / 幂迭代 / 悬挂节点）即本作业的**全部理论依据**。

### 89.2 我们这边的现状：算法与脚本**早已就绪**，只差按下开关

- `crawler/pagerank.py`（约 175 行）：重定向折叠 → 去自环去重 → numpy `bincount` 幂迭代，**悬挂节点均分**；
  公式用 **Brin98 原文** `PR(A) = (1-d) + d·ΣPR(Ti)/C(Ti)`，d=0.85 ⇒ `ΣPR = 代表节点数`（每节点基准 1.0）。
- 取数口径（写死在 docstring 里，2026-09 定的，别改）：
  **节点 = `url` 表全部 URL**（pending/failed/skipped 也在内，它们有入边没出边 = 悬挂节点）；
  **边 = `link` 表**（站内边），`n` 列（同页同目标重复次数）**不参与**，出度按**去重后**算；站外 `link_ext` 不参与。
- 触发命令（`crawler/README.md` 与 `data/README_数据说明.md` 都写了）：
  ```bash
  python3 -m crawler.run --pagerank --pagerank-out crawler/data/pagerank.csv
  ```

  > ⚠ **本节这条命令的路径已被 §90.5 取代**：`crawler/data/pagerank.csv` 现在是**两列交付物**，
  > 全量四列版请写 `crawler/data/pagerank_full.csv`，交付物另由 `工具/make_pagerank_deliver.py` 生成。
  > 产出表 `pagerank(url_id, pr, indeg, outdeg)`；导出 CSV 四列 `url,pagerank,in_degree,out_degree`。
  >
- **规模与耗时**：站内边 **28,592,953**；`url` 表 **947,419** 行。§0 预估"约 10 秒"是**纯迭代**的时间，
  实际还要加读图（2,859 万条边从 SQLite 拉进 numpy）—— 真实端到端以实测为准（本机 9p 上 I/O 是瓶颈，见 §27）。
- ⚠ `pagerank` 表当前是**空表**（每次 `Store` 连接都会按 SCHEMA 建出来），**没有算过**；`pagerank.csv` 不存在。

### 89.3 开工前需要拍板的两个口径（用户未确认前不导出交付物）

1. **"之前爬虫得到的 URL 集合"指哪一份？** 最自然 = 作业 1 交的 **`pages.csv` 的 711,025 条**。
   但 `pagerank` 表覆盖 `url` 表**全部** 947,419 行（含 failed / pending / 重定向别名）。
   计划：**图按全库算**（保证数学正确），**交付物按 `pages.csv` 的集合裁剪**，全量版另存一份留档。
2. **交付 CSV 的列**：现有导出是 4 列（多带 `in_degree`/`out_degree`）。
   作业原文只说"每个 URL 的 PageRank 值"，**最稳的是 2 列 `url,pagerank`**，另出一份 4 列的给我们自己看。

### 89.4 计划（等用户点头再执行）

1. 跑 `--pagerank`（图按全库）→ 看日志里的 `ΣPR ≈ 代表节点数`、悬挂节点占比、最高 1% 占比（重尾检查）；
2. 导出全量 4 列 + **按 `pages.csv` 裁剪的 2 列交付版**；
3. 交付版做**行数与 URL 集合**的双向断言（对方 ⊂ 自身、且 711,025 行齐全）；
4. 把结果与口径写回 `项目文档/主要结果.md`（新增"作业 3"一节）+ 本文件；
5. **不碰**索引 / 检索 / 测试集 —— 那些是作业 4/5 以后的事。

### 89.5 ⚠ 执行期的踩雷提醒（沿用旧教训）

- 交付 CSV **切勿用 Excel 保存**（§84 的 10 行损坏就是教训）；导出后立刻算 sha1 记录。
- 长命令与需要常驻的进程用 `tty=true` 的常驻会话跑，别用 `| tail` 卡输出。
- 读 2,859 万条边是一次性大 I/O，**别和其它大扫描并跑**（内存/9p 页缓存）。

<a id="s90"></a>

## §90 作业 3 执行完毕：PageRank 已算 + 交付物落盘 + 审计扩章（2026-10-16 18:30）

**用户决定**：按**现在这版正确的** `pages.csv`（711,025 条）做交付集合 —— 10-09 交出去的那版
`pages.csv` 已被 Excel 损坏过，无法撤回，不再管它。

### 90.1 平台选择：在 ext4 快盘副本上算（§27 的老结论照用）

- `cp crawler/data/crawl.sqlite /tmp/pr/crawl.sqlite` —— **2.78GB / 52 秒**（9p 读 ≈ 53MB/s），
  两边 `url` 947,419 / `link` 28,592,953 行数一致后才开工。
- 为什么要搬：审计在 9p 上要 ~32 分钟、在 ext4 上 40 秒（§73 的老实测）；
  读 28.6M 条边 + 写 947k 行 PR 在 9p 上不值得赌。
- ⚠ **没有用 `crawler.run` 的自动 fastdata 搬运**：标记文件 `crawler/.fast_data` 指向
  `~/crawler_temp`，在受控沙箱里写不进去。改为**自己 `cp` 到 `/tmp` +
  直接用 `Store(db_path)` 指向副本**，完全不碰 `crawler.run` 的搬运逻辑，也不改仓库状态。

### 90.2 计算

- `python3 /tmp/pr/run_pr.py`（薄驱动：`Store("/tmp/pr/crawl.sqlite")` → `pagerank.compute()` → `export_pagerank()`）。
- 图装载 **37.5s**：947,419 URL → **938,833 代表节点** / **28,576,874 边**
  （原始 28,592,953，折叠 8,586 个别名，去重去自环后）。
- 迭代 **79 轮 / 22.7s**，端到端 **63s**。**ΣPR(代表) = 938,833 = 代表节点数**（精确）。
- 悬挂节点 **255,294（27.2%）**；**最高 1% 拿走 63.5%**（重尾）；PR 范围 **0.241484 ~ 6602.181603**；
  第一名 `http(s)://www.ruc.edu.cn/`（入度 201,866）。
- 结果 JSON 留在 `/tmp/pr/stats.json`（会随重启消失），关键数字已抄进本节与 `主要结果.md` §8。

### 90.3 交付物

- `crawler/data/pagerank.csv` —— **711,025 行**，两列 `url,pagerank`，**顺序逐行等于 `pages.csv`**，
  sha1 `cbb2839f03c45091a3a5c947cfc96685d7773446`。
- `crawler/data/pagerank_full.csv` —— **947,419 行**，四列（多 `in_degree` / `out_degree`），全库留档。
- **踩坑（记一笔）**：第一版交付物是手写 `f"{u},{pr}\n"`，而 `pages.csv` 里有 **3 条 URL 含逗号**
  （`...ShowClass.asp?unit=Mission,%20Vision%20and%20Values` 等），裸拼 CSV 直接把行拆烂；
  改用 `csv.writer`（自动加引号）后修复。**教训：凡是从库里往 CSV 里写 URL，一律走 csv 模块。**

### 90.4 新增可复现脚本：`工具/make_pagerank_deliver.py`

- 输入 = `pagerank` 表 + `pages.csv`，输出 = 交付物；**自带"行数 / 逐行顺序 / 集合相等"三项自查**，
  任一不过就非零退出、不写半个文件。
- 从主库重跑一次，**sha1 完全一致**（`cbb2839f…`）⇒ 交付物可复现。

### 90.5 顺手修掉的一个隐患

- `工具/auto_full_crawl.py` / `工具/finalize_crawl.py` 的收尾第 3 步原本写
  `--pagerank-out crawler/data/pagerank.csv`（**四列全量版**）—— 会**直接覆盖两列交付物**。
  已改成写 `crawler/data/pagerank_full.csv`，并在收尾里**追加一步** `工具/make_pagerank_deliver.py`。

### 90.6 主库写回与审计扩章

- 写回：`Store("crawler/data/crawl.sqlite").save_pagerank(rows)` → **947,419 行 / 4.8 秒**（9p 上也不慢），
  随后 `wal_checkpoint(TRUNCATE)`。写回后与计算源逐项一致
  （行数 / Σpr / Σindeg / Σoutdeg / min / max / 零入度条数全等），主库 `PRAGMA quick_check` = **ok**，
  体积 2.7756GB → **2.7926GB（+17MB）**。`pagerank` 表**不再是空表**。
- **审计加 D 段**（`工具/audit_data_full.py`，永久保留）：缺行 / 多行 / `pr<=0` / 度数负数 /
  **重定向别名与代表节点 PR 不一致** / **ΣPR(代表) == 代表节点数**（用
  "Σ全部行 − Σ别名 = Σ代表" 恒等式算，不需要重跑折叠）。
- 审计复跑：`python3 工具/audit_data_full.py --quick --db /tmp/pr/crawl.sqlite --sample 20` →
  **全部通过（31.6s）**，其中 D 段 6 项全 OK。跑审计用副本是为了快；主库侧另有 `quick_check` + 上述逐项比对。

### 90.7 文档同步

- `crawler/data/README_数据说明.md`：交付物表加 `pagerank.csv` / `pagerank_full.csv` 两行；
  把"PageRank 没算"那条改写成本轮的全部数字。
- `crawler/README.md`：用法第 5 条拆成"先全量、再裁交付物"两步；`pagerank` 表的说明更新。
- `项目文档/主要结果.md`：新增 **§8 PageRank 计算**（任务/口径/结果/验证/复现/边界）。
- 本文件：目录 **98 个 § / 98 个锚点**。
- **未做**（用户未通知）：索引、检索、测试集、HITS。

### 90.8 下一步

- 等作业 4/5 的要求；若要求里出现"用 PageRank 参与排序"，`pagerank` 表已就绪可直接 JOIN。
- **用户 2026-10-16 表示「以后大概率不会再补页面了，也许」** —— 即默认**不再重算 PR**；
  真要是补了，按下面顺序重算（新旧分数不可比）：
  `--pagerank --pagerank-out crawler/data/pagerank_full.csv` → `工具/make_pagerank_deliver.py`。

<a id="s91"></a>

## §91 交付前清扫：进度看板刷新、§0 台账更新、集训目录去渣、/tmp 回收（2026-10-16 19:05）

用户："其他地方看看有什么可以更新/清理的，都做了，昨晚我就准备上交文件了。" —— 于是做了一轮全库巡查。

### 91.1 进度看板：**本来就过期了**（脚本 + 产物都改了）

- `crawler/进度看板.md` 停在 **2026-10-04 22:27**，第 6 节还写着"PageRank 同理（等要求）"。
- 改了 `工具/refresh_dashboard.py`（**三处**）：
  1. 交付物清单补 `pagerank.csv` / `pagerank_full.csv` 两行；
  2. 新增 **§5b PageRank（作业 3）** 小节（表行数 / 代表节点 / ΣPR(代表) / 悬挂 / 零入度 / PR 范围）；
  3. 标题改「第一阶段（爬虫 + PageRank）」，第 6 节改成"三项作业均已交付，等作业 4/5"。
- ⚠ **踩了个小坑（已修）**：PageRank 那段一开始写在 `conn.close()` **之后** → 查询抛异常被 `except` 吞掉，
  看板照常生成但 §5b 显示"表为空"。**挪到 `conn.close()` 之前**后正常（对照过两次输出）。
- 重新生成：`python3 工具/refresh_dashboard.py` → **2026-10-16 19:00**，83s / 157s 两次，
  §5b 数字与 `pagerank` 表逐项一致（947,419 / 938,833 / ΣPR 938,833.0 / 悬挂 255,294）。

### 91.2 §0 的"下一步"台账：把已闭合项标掉（**§0 是全局唯一真值，就地覆盖**）

- **新增第 0 条**：三项作业全部交付完毕（1 爬虫 10-15 / 2 查询集合 10-15 / 3 PageRank 10-16），
  其余 1~9 条降级为"过程台账"，并记下"大概率不再补爬"。
- 第 1 条：`主要结果.md` **243 行 → 348 行**（§8 新增作业 3）。
- 第 2 条：`pages.csv` Excel 损坏的"**尚未执行**" → **已于 10-15 21:00 修好（§84）**，本条闭合。
- 第 5 条：**交货日 SOP 已执行**（10-15 交付），标掉，留命令以备复爬。
- 第 6 条：~~作业 2/3 要求仍未下发~~ → 2026-10-16 全部下发并完成。
- 第 8 条：**作业 2 实际是"信息需求+查询"问卷**，不是索引作业；索引/近重复等后续要求。
  （这条以前写错过，正好一并纠了。）

### 91.3 去年集训目录去渣

- 删 `2025编程集训/代码/day3-4练习/.DS_Store`（6148B 的 macOS `Bud1` 文件）。
- 删两个**空目录**：`search_demo_abstract/`、`students_evaluation/`。
  **删前先在 68 条去重明细里逐条核对**：这两个目录只涉及 **13 条 `__MACOSX`**，**没有任何真实文件被删过**
  —— 也就是说它们**一直是空壳**，从来没解压出东西（不是 §87 造成的丢失）。
  课程官方 Web UI 参考实现在 GitHub `https://github.com/hyp1231/search_demo`，链路没断。
- `2025编程集训/README.md` 的对应行改成删除说明（含"一直是空壳"的证据与 GitHub 链接）。
- 复查：全仓库（html 除外）`.DS_Store` / `__MACOSX` / `._*` / `.ipynb_checkpoints` **全 0 命中**。

### 91.4 备份与日志：**查过，按既有规则全保留**

- `python3 工具/prune_backups.py --dry-run` → **待删 0 个**。
  - `crawl.sqlite.slow_backup`（2.78GB）就是"上一个版本"（整库快照保留 1 个 = 它）；
  - `pages.csv.bak-20260928b` / `pages_with_aliases.csv.bak-20260928b`（192MB）是每类交付 CSV 留的那 1 个；
  - §65 已验证过这些"是当前库的真子集"，删它们不丢 URL/边 —— 但**规则要求留 1 个**，所以留着。
- `crawler/data/backup/` 只剩 4 个文件（含 Excel 损坏版全量留档 95.6MB，**事故凭证，不删**）。
- `crawler/data/logs/` 顶层是 10-04 最后一轮的运行日志（约 11.8MB，其中 `page_cms_title.before-*.tsv` 11.6MB
  是 CMS 标题修复前的全表留档，回溯"张冠李戴"范围靠它）；09-24~09-29 的已进 `archive/*.tar.gz`。**不动**。

### 91.5 /tmp 回收

- 删 `/tmp/pr/`（2.7GB：主库副本 + 中间 CSV + 日志）和 `/tmp/ruc_crawl_data`（空壳）。
  这些都是**可再生成**的中间产物（交付物已在仓库里），删掉不影响任何结果。`/tmp` 占用回到 17G/1007G。

### 91.6 复查结果

- 空目录：只剩 `.agents` / `.codex` / `.git`（工具运行时自己建的，不动）。
- `工具/*.py` 语法编译全过；`项目文档/全过程记录.md` 目录 **99 个 § / 99 个锚点 / 0 断链**。
- `crawler/data/pagerank.csv` 未受影响（sha1 仍是 `cbb2839f…`）。

<a id="s92"></a>

## §92 助教最终 URL 清单复核：补抓、停机存档、最终覆盖率 99.95%（2026-10-21 至 10-22）

### 92.1 输入与审计口径

- 助教最终清单：`作业要求/作业1爬虫要求/ruc_urls2026.json`，**753,315 条，全部唯一**。
- 审计工具：`工具/audit_ta_coverage.py`，不依赖 SQLite，直接拿交付 CSV 与 JSON 比对；
  依次认 **strict / http↔https / 尾斜杠增删** 三种命中。
- 旧交付物基线 `pages_with_aliases.csv`（719,611 行）已命中 **696,277 条（92.43%）**，缺 **57,038 条**。
- 补抓后追加 `backfill_pages_with_aliases.csv`（94,308 行），放宽命中 **715,559 / 753,315 = 94.99%**，缺 **37,756 条**。
  明细：strict 692,213 / scheme 23,242 / slash 104。审计 CSV：`crawler/data/coverage_ta2026.csv`
  （sha1 `d78c5542…`）。
- 缺口的当前状态：**pending 37,426 / failed 250 / skipped 79 / 未进本轮库 1**。因此绝大多数不是死链，而是尚未跑完。

### 92.2 为什么此前会漏：一处规则误拦 + 主机礼貌性瓶颈

- `config.SKIP_URL_PATTERNS` 原先把 `advancedSearchResult.do` 当空壳检索页拦掉；实测该路径返回
  `200`、约 39,670 字节、标题“检索结果”，属于真页面。已于本轮从跳过规则中移除。
- 缺口高度集中，不能靠 64 个线程平均扫：`rdcy` 15,422 / `rkyj` 14,211 / `g` 3,232 /
  `peixun` 2,265 / `www.imi` 1,883，五站合计 **37,013 条（98.0%）**。
- 临时加 `HOST_CONCURRENCY_OVERRIDE`：只对这五站及 `www.law/law/cjjc/wenku` 允许每主机最多 4 个在飞请求；
  其他主机仍 1 个。**这是补抓专用的放宽，不是全站长期礼貌策略**，以后再跑前应重新评估。

### 92.3 本轮补抓与停机存档

- 运行命令（23:39:25 启动）：
  `python3 -u -m crawler.run --seeds crawler/seeds_ta_missing_20261021.txt --ta-list crawler/seeds_ta_missing_20261021.txt --workers 64`
- 23:43:06 收到用户停止指令，SIGINT 正常收尾；**最终在飞 0**，状态已提交：
  `done 91,829 / failed 3,476 / redirect 2,479 / skipped 21,722 / pending 144,487`，共 263,993 条 URL、549 个主机；
  `page` 91,829 / `link` 3,592,009 / `link_ext` 355,660。
- 助教集合本轮最终：`done 18,880 / failed 252 / redirect 1,975 / skipped 81 / pending 37,806`。
  与 CSV 宽松审计的 37,756 缺口相差 50 条，来自重定向别名与两种口径的差异，按 CSV 的 94.99% 为准。
- 停机快照：`crawler/data/backup/backfill_20261021_2343_stop.sqlite`（316MB，sha1 `b663f097…`，`quick_check=ok`）；
  稍早快照：`crawler/data/backup/backfill_20261021_2337.sqlite`（291MB，`quick_check=ok`）。
- 本轮导出：`crawler/data/backfill_pages_with_aliases.csv`（94,308 行；sha1 `da37a3d0…`）。
- 下次续跑种子：`crawler/seeds_ta_missing_20261021_remaining.txt`（37,756 行；sha1 `9e18fb29…`）。

### 92.4 当前执行口径

- 当前 `crawler/data/crawl.sqlite` 是符号链接，指向本轮补抓库；**不是旧 711k 全量库**。
- 爬虫已停、无后台抓取进程；`crawl.sqlite` 可直接作为续跑断点。若继续，只需用上面的 remaining 种子重跑同一入口；
  TA 页是最高优先级，顺带发现的新 URL 会排在后面。
- 不打算为了“清空队列”去抓 144k 条额外 pending：本轮目标始终是助教清单覆盖，额外页面只在空闲并发时顺带获取。

### 92.5 ⚠ 旧全量数据库损坏事故（不可忽略）

- 今晚为了让新补抓库也落在快盘，`fastdata` 把旧主库移动到
  `~/crawler_temp/crawl.sqlite`；随后一次 64 worker 重启中，旧主库没有被完整保留。
  当前只剩损坏的约 34MB 文件与约 71MB WAL，`integrity_check` 报 `database disk image is malformed`，`url` 表不能读。
- 已排查：WSL 虚拟盘 `debugfs lsdel` 为 **0 deleted inodes**；仓库内没有完整 2.79GB 副本；
  未执行 `wsl --shutdown`；Windows 卷影副本检查因无管理员权限未完成。**目前不能声称旧库可恢复。**
- 损坏现场全部保留在 `crawler/data/backup/20261021-corrupt/`，**绝对不要删除**；它是事故凭证。
- 仍完好的旧成果：`pages.csv` 711,026 行、`pages_with_aliases.csv` 719,612 行、`pages_index.csv` 468,852 行、
  `pagerank.csv` 711,026 行、`pagerank_full.csv` 947,420 行，以及约 21.5GB `html/` 原始页面。
  这些可继续作为作业 1/3 的历史交付物与内容语料。
- ⚠ 但旧库里的完整链接图已丢失；`pages_index.csv` 不是完整的 URL→内容/边映射。**如果要用新增页面重算 PageRank，
  必须先恢复旧库或重抓全量重建图，不能直接拿当前补抓库算出一个“新 PR”冒充全站结果。**
- 当前 `pagerank.csv` 仍是 2026-10-16 那版旧语料结果，未按今晚新增页面重算；后续是否重算取决于最终是否还需要补页面。

### 92.6 本轮文档同步

- `项目文档/主要结果.md` 新增助教清单覆盖复核小节与旧库事故警告。
- `crawler/data/README_数据说明.md` 改写“权威库”口径，区分旧全量成果与新补抓库。
- `crawler/data/backup/README.md` 记录停机快照与损坏现场。
- `crawler/README.md` / `作业要求/作业1爬虫要求/README.md` 补 JSON 清单、`--requeue-seeds`、审计工具与续跑入口。
- `crawler/进度看板.md` 顶部加当前状态横幅；**下方 2026-10-16 数字是旧全量库历史快照，不能再当当前库状态**。

### 92.7 最终补抓完成：助教清单覆盖 99.95%（2026-10-22 12:35）

- 用户 10-22 上午从断点续跑；为提高吞吐做了两次受控调整：`--workers 96`，并只对占缺口 92% 的
  `rdcy` / `rkyj` 覆盖历史页数 ramp（`HOST_INTERVAL_OVERRIDE = 0.15 / 0.25`），robots、429 退避和失败熔断保持不变。
  12:34 助教集合首次达到 `done 34,208 + failed 262 + redirect 3,205 + skipped 80 = 37,755`，已全部出结论，遂停止进程。
- 停止时全库统计：`done 367,675 / failed 12,813 / redirect 8,822 / skipped 90,572 / pending 77,123`；
  停机在飞 0，`quick_check=ok`。额外 pending 是新发现的站内页面，不是助教清单缺口，本轮不继续清空。
- 最终导出 `crawler/data/backfill_pages_with_aliases_20261022.csv`（376,497 行，sha1 `d7ef3c86…`），
  用旧 `pages_with_aliases.csv` + 本轮导出重新审计：
  **strict 733,963 / scheme 18,906 / slash 104 / 宽松 752,973 / 753,315 = 99.95% / 缺 342**。
  明细 `crawler/data/coverage_ta2026_final.csv`（sha1 `577d61dc…`）。
- 剩余 342 条全部有结论：`failed 262`（empty_body 121 / 404 88 / too_many_redirects 37 / 502 6 / 403 5 / 500 4 / timeout 1）
  + `skipped 80`（junk_url 47 / octet-stream 27 / robots 5 / redirect_out_of_scope 1）；无 `missing`。
- 最终停机快照：`crawler/data/backup/backfill_20261022_1235_final.sqlite`（1.1GB，sha1 `9a04bb63…`，`quick_check=ok`）。
- **PageRank 警告不变**：这份最终库包含本轮新增页面，但旧全量库的完整链接图仍不可用；`pagerank.csv` 仍是 10-16 旧语料结果，
  不能直接用本库静默重算全站 PR。若要重算，必须先恢复旧库或重建统一全图。

### 92.8 独立复核：覆盖成立，但补抓表标题不能反向覆盖旧表（2026-10-22）

- 用标准 CSV 解析器重跑 `coverage_ta2026_final.csv`：753,315 行、无列宽异常，
  hit 752,973 / missing 342；342 条全部能在当前补抓库中查到状态与原因，**没有未处理 URL**。
- 当前库 `quick_check=ok`、外键检查为空、`done` 页面缺失 0、孤立 page 0；CSV 与文档中的 sha1 一致。
- 但补抓表 `backfill_pages_with_aliases_20261022.csv` 的标题是**新库原始标题**，没有经过 10-04 的 CMS/入链修复：
  与旧 `pages_with_aliases.csv` 重叠 309,601 条，其中 71,121 条标题不同；补抓表另有 15,656 个空标题，
  其中 4,587 条可从旧表补齐。补抓表实际新增唯一 URL 66,896 条，两表并集 786,507 条。
- 因此覆盖结论不受影响，但后续合并语料时必须**旧表同 URL 标题优先**，新表只补旧表没有的 URL；不得反向覆盖 `pages.csv`。
  该口径已写入 `项目文档/主要结果.md` §9.5 与 `crawler/data/README_数据说明.md`。

### 92.9 342 条缺口现场复核：能打开 ≠ 有可抓正文（2026-10-22）

- 用户指出“助教 URL 来自其他同学，按理都能打开”。为验证这一假设，新增只读探针 `工具/probe_ta_missing.py`：
  绕过代理、启用校园 DNS、每 host 间隔 0.5s、正文最多读 256 KiB、不写库。
- 342 条逐条 GET 的当前结果：55 条 HTTP 200 HTML，121 条空响应，88 条 404，41 条 502，27 条非 HTML，
  5 条 403，4 条 500，1 条 timeout。原明细表已于 2026-10-23 按用户要求删除（历史 sha1 `7f8753e8…`）。
- 55 条“能开”的页面没有一条是目标正文：37 条落到 CAS/统一身份认证登录，5 条邮箱登录，12 条文库列表/版权错误，
  1 条微信 OAuth。其余空响应是服务端对非浏览器/无会话请求直接返回空体，部分页面即使在浏览器里也需要 JS 或登录。
- 结论：这些 URL 不应当作为正文本页回填；否则只会把登录壳页和检索列表页写进语料。覆盖率维持 99.95%（缺 342）。
- 2026-10-22 用户又亲自抽查了上面的样本，确认大部分仍无法得到正文；不再为这批死链继续补抓，342 条维持收口。

<a id="s93"></a>

## §93 Week7 材料入库 + 上下文占用/交接检查（2026-10-22 晚）

### 93.1 材料同步

- 新增源文件：`课件/Week7-内容索引子系统.pdf`（53 页）、`阅读材料/Week7-reading-Li1992.pdf`（8 页）、
  `阅读材料/Week7-reading-Cancho2003.pdf`（4 页）。
- 运行 `python3 工具/pdf_to_kb.py`：**新增 3 / 更新 0 / 跳过 27 / 失败 0**，manifest **27→30**；
  `--list` 随后检查应为 30 份全 OK、无 STALE。
- 新增摘要：
  - `课件+材料知识库/知识总结/Week7-内容索引子系统.md`：PageRank 回顾、lexicon/正排/倒排、
    文本处理、Heaps/Zipf、索引规模与磁盘布局、外存归并；末节明确列出未渲染的纯图页。
  - `课件+材料知识库/知识总结/Week7-阅读材料（Zipf 定律）.md`：Li1992 的随机文本构造、
    长度→rank 变换与 \(\alpha=\log(M+1)/\log M\)；Cancho2003 的对象—信号模型、
    最小努力成本与 \(\lambda^*\approx0.41\) 相变。
- `课件+材料知识库/README.md` 已把材料数改为 **30**，并加入 2026-10-22 增量段。
- `作业要求/课程要求.md` 的本地材料台账已同步：课件加 Week7 行，阅读材料 **12→14 篇**。
- **作业要求未更新**：Week7 没有新作业；PageRank 仍以网站 `作业要求/pagerank计算/作业3要求.txt`
  和 Week6 的 PageRank 理论为准。Week7 是后续索引/检索的基础。

### 93.2 当前对话上下文

- 当前线程：`01a0e5e1-b742-7f03-9364-b81196567e6c`（`智能信息检索启动文档.txt` 中的 resume 命令之一）。
- 会话记录文件：`~/.codex/sessions/2026/09/28/rollout-2026-09-28T10-39-30-01a0e5e1-b742-7f03-9364-b81196567e6c.jsonl`
  —— 约 **104 MB / 24,600+ 行**（原始记录会一直保留并增长）。
- 压缩前峰值：`input_tokens=220,956` / `model_context_window=258,400`，约 **85.5%**，因此触发了上下文压缩。
- 收尾实测：最近一次活跃请求 `input_tokens≈115,833`，约占窗口 **44.8%**；累计线程用量约 **4.0 亿 tokens**
  （含大量缓存命中，不等于当前上下文长度）。当前不是接近上限的状态。
- 原始会话太大仍会拖慢加载；交接所需信息已足够自包含，**下一阶段建议新开对话**，只按 §0 的清单跳读。
- 交接所需的信息已经落在：本文件 §0/§92.9/§93、`智能信息检索启动文档.txt` 顶部、
  `课件+材料知识库/README.md`、`项目文档/主要结果.md` §9 与 `crawler/data/README_数据说明.md`。

### 93.3 对下一阶段的可用点（口头结论的留档）

1. **立即作业仍是 PageRank**：Week7 不改变 PageRank 公式、迭代或悬挂节点口径；不要因为新课件重算或改交付格式。
2. **索引阶段再用 Week7**：文本处理链（tokenize → normalize → stopping → stemming）不可逆，
   现代系统默认少做 stemming/停用词删除；后续若建倒排索引，应优先保留原文，查询侧再轻量规范化。
3. **规模估算**：Heaps（\(V=kL^b\)）估词表，Zipf（\(f_r\propto1/r\)）估头词长 posting 与尾词长尾；
   这决定了词典压缩、posting 压缩、跳表和分布式构建的必要性。
4. **阅读材料的报告口径**：Zipf 不是“语言优越性”或语料质量的证明；Li1992 说明随机文本也可出现，
   Cancho2003 说明它可来自最小努力权衡。报告中不要写“符合 Zipf 所以语料好”。

### 93.4 新对话交接卡（2026-10-22 收尾）

> 2026-10-23 迁移：交接卡已从 `智能信息检索启动文档.txt` 移入 `项目文档/对话操作手册.md` §0，旧状态留档移入该手册附录 A；本节保留 10-22 当时的记录。

- （历史）`智能信息检索启动文档.txt` 顶部当时已重写为 **[00] 新对话交接卡**：当前事实、10 分钟阅读顺序、
  数据红线（旧库损坏、补抓库不能直接重算全站 PageRank、不删备份/不用 Excel 重存 CSV）、
  运行安全与三条自检命令都集中在首屏；以下旧状态明确标为历史。
- （历史）当时的新对话最小读法：启动文档 `[00]` → 本文件 §0/§93/§92.9 → `主要结果.md` §8/§9 →
  `crawler/data/README_数据说明.md` 顶部。只有改爬虫才读 `crawler/README.md`；
  只有进入索引/检索阶段才读 Week7 两份总结。
- 自检实测：`crawler.smoke_test` **61/61 通过**。`audit_data_full.py` 依赖旧全量 schema，
  对 10-22 补抓快照会在 B 段报 `no such table: page_meta` —— 这是 schema 差异，不是数据损坏；
  补抓快照只用 `pragma quick_check` + `url` 状态计数检查。该警告已同步到数据说明顶部。
- 补抓快照最终复核：`pragma quick_check = ok`；状态计数为
  `done 367,675 / failed 12,813 / pending 77,123 / redirect 8,822 / skipped 90,572`。

### 93.5 URL 总量核对与旧库残骸（2026-10-22 收尾）

用户问“现在总共多少 URL”，此前只有 §9.5 的“两表并集 786,507”散落在结果文档里，没有统一定义。补算结果：

| 口径                       |                数量 | 组成                                                   |
| -------------------------- | ------------------: | ------------------------------------------------------ |
| 成功页面（canonical done） |   **774,058** | 旧 `pages.csv` 711,025 + 补抓新增 done 63,033        |
| 成功页面 + 本轮新增别名    |   **782,864** | 774,058 + 新 redirect 8,806                            |
| 含旧交付重定向别名         |   **786,507** | `pages_with_aliases.csv` 719,611 + 补抓表新增 66,896 |
| 所有登记 URL 身份          | **1,013,764** | 旧 `pagerank_full.csv` 947,419 + 补抓新增身份 66,345 |

`pagerank_full.csv` 的 947,419 条包含旧库的 failed/pending/skipped/别名；因此第四行不能当作成功页面数。
助教清单 753,315 只是覆盖率基准，也不是我方总量。

**旧库残骸复核**：对 `crawler/data/backup/20261021-corrupt/crawl.sqlite` 只读打开，
`quick_check` 报多处 B-tree 错误；仍能读出 `page=464`、`link=11,306`、`link_ext=1,091`，
但 `url` 查询直接报 `database disk image is malformed`。这不足以恢复旧 2.79GB 全量链接图。

**未完成事项**：新增 63,033 个成功页面尚未进入 `pagerank.csv`；最终重算必须先重建旧图、
或重新抓取全站重建统一图。当前 `pagerank.csv` 保持 2026-10-16 旧语料结果，不覆盖、不冒充最终版。

### 93.6 文件放置规则（2026-10-22 用户指定）

需要用户人工验证或查看的名单、CSV、TXT、报告，**直接放在项目根目录** `智能信息检索导论/`
这一层，不再放进 `logs/`、`archive/` 等小文件夹。内部日志、归档和运行临时文件仍可放子目录。

本轮曾把 342 条探针明细放到项目根目录；该表已于 2026-10-23 按用户要求删除，
`工具/probe_ta_missing.py` 仍可重新生成同类明细。

### 93.7 根目录存放规则补完 + Week7 批注入库（2026-10-22）

- 按用户确认，“一进来就能看到”的待核验文件应直接放项目根目录，而不是 `crawler/` 或其子目录。
  `crawler/data/README_数据说明.md` 与 `crawler/data/logs/README.md` 的旧路径残留已同步修正/标注。
- Week7 PDF 于 20:33 重存（sha1 `ab4f9b60…`），正文文本重新提取后 `--list` 恢复 `OK`。
  新增文字不在正文层，而是 p.25 两条 PDF FreeText 批注：`half` 与 `1/12`，即 Zipf 教学简化模型中
  出现 1 次/3 次的唯一词占比。
- `Week7-内容索引子系统.md` 已补教学模型 \(1/[n(n+1)]\)、p.23 经验截距（TREC `0.67` / Google n-gram `0.59`）
  以及“真实语料只是 log-log 近似”的边界说明；p.23/p.25 页面图已归档。
- 本次仍**没有新作业要求**，未改动爬虫、数据库、交付 CSV 或 PageRank。

### 93.8 全局 PageRank 输入审计与补图边界（2026-10-22）

- 新增只读工具 `工具/audit_global_pagerank_inputs.py`，核对旧成功页的 URL→HTML 映射、当前库链接表和旧重定向别名。
- 实测：`pages.csv` 711,025 行（宽松身份 678,715）；`pages_index.csv` 468,851 行；当前补抓库 367,675 done、
  14,650,592 条 `link`、353,760 个有出边的来源页；本地 HTML 621,478 份。
- 旧成功页可复用覆盖 **521,095 / 678,715 = 76.78%**；缺出链 **157,620** 页。旧别名 6,298 个，其中
  **2,915** 个缺 redirect 目标。缺口集中在 `news1` 72,438、`jjll` 16,351、`rkyj` 14,136、`rdcy` 12,778、`cmst` 12,757。
- 结论：**不需要重爬 78 万页**。可复用当前库 353,760 个来源页的边，并离线解析约 228,554 个旧映射页；
  网络只需定向补 157,620 页 + 2,915 个别名。按 10-22 实测 22–26 页/s，网络约 2 小时，
  加上离线图构建、去重和校验，现实预估 **3–5 小时**；全量重爬按同速率仅网络就约 10 小时，通常 12–24 小时。
- 已落盘：`crawler/data/link_graph_missing_sources_20261022.tsv`（157,620 行）、
  `crawler/data/link_graph_missing_aliases_20261022.tsv`（2,915 行）、
  `crawler/data/global_pagerank_input_audit_20261022.json`。
- 342 条缺口确认与这张链接图是两件事；确认 342 不会恢复旧链接表。本次没有启动网络补抓或 PageRank。
- 用 `pagerank_full.csv` 量化影响：缺页占旧 PR 质量 **4.94%**、旧出边 **19.83%**、旧入边 **2.20%**；
  其中 23,669 页旧出度为 0。真正需要联网恢复出链的约 133,951 页，再加 2,915 个别名，共约 136,866 个请求。
  结论：不是全盘报废，但足以让新闻/期刊/学院导航区排名偏移，不能把 77% 的图冒充最终全局 PageRank。

### 93.9 WorkBuddy 修订版 342 条复核（2026-10-22 21:08）

- WorkBuddy 完成二次内容甄别：342 条中真正取到目标内容的只有 **6 条**（完整正文 5 + 报告落地页 1），
  其余 336 条是 404/502、空响应、登录墙、列表页、JS 应用壳页或异常壳页。
- 6 条均可在当前补抓库中定位，但状态均为 `skipped`，原因是
  `ctype:application/octet-stream`：服务器把 HTML 标成了二进制类型，爬虫在读取正文前就跳过了。
- 若后续把这 6 条按 HTML 嗅探入库，助教集合剩余缺口将从 342 降到 336，覆盖率约 **99.955%**；
  目前尚未修改数据库、`pages.csv` 或 PageRank。
- WorkBuddy 的三份结果文件保持原样，未覆盖、移动或删除；本次只读取和分析。

### 93.10 正文入库与链接图重建断点（2026-10-22 23:49）

- `~/crawler_temp` 在当前容器里是只读挂载，原库无法写；把 1.1GB 主库复制到
  `/tmp/crawl_work/crawl.sqlite` 后只改了仓库符号链接，原文件与备份未动。
- 新增 `工具/ingest_verified_pages.py`：只处理 WorkBuddy 确认的 6 个 URL，按正文嗅探接受
  `application/octet-stream` 的 HTML，6/6 成功；`done` 367,675 → 367,681，新增 202 条站内边、17 个新图节点。
- 新增 `工具/rebuild_links_from_local_html.py`：流式读 `pages_index.csv`，12 进程解析本地 HTML，
  222,062 页 / 9,130,779 条边 / 0 错误；9p 页缓存用 `fadvise` 释放，内存余量全程 >9GB。
- `工具/register_graph_only_urls.py` 登记旧出度为 0 的 23,669 个节点（新建 11,633）。
- 给 `crawler.run` 增加 `--seeds-only`、`--no-fast-switch`；只处理显式种子、不装载库内其他 pending、
  不扩链。`crawler` 的 Session 与 robots 请求均改为 `trust_env=False`/显式无代理；
  `octet-stream` 先读正文嗅探，再决定是否作为 HTML 解析。
- 定向补链从 136,866 条中完成 102,146；剩余 34,720（news1 31,666、rkyj 2,258），
  已写 `link_graph_refetch_remaining_20261022.txt`。中途为提速曾把 news1 临时调到 16 在飞/0.05s，
  用户要求减速后已恢复为 4 在飞/0.15s。
- 停机断点：done 696,894 / failed 12,718 / pending 41,848 / redirect 11,269 / skipped 226,425；
  link 28,513,275，`quick_check=ok`，WAL checkpoint 完成。快照
  `backup/full_graph_progress_20261022_2340.sqlite`（2.2GB）已落仓库。
- 未完成：剩余 34,720 条网络补链；之后重新审计缺链、核对助教覆盖，再决定是否重算全局 PageRank。
  本次没有重算、没有覆盖旧 `pagerank.csv`。

**2026-10-23 02:34 续跑停机更新**：本轮继续处理 27,652 条，随后重新装载剩余清单再处理 10,151 条。
原 34,720 条中仅剩 23 条 pending，全部是 `ims/scg/ds` 三站 timeout；其余为 done 31,645、failed 97、
skipped 480、redirect 2,475。停机统计：done 728,541 / failed 12,720 / pending 10,180 / redirect 11,290 /
skipped 226,425，page 728,541、link 29,707,226，`quick_check=ok`。快照
`backup/full_graph_progress_20261023_0234.sqlite`（2,424,688,640 字节），01:51 同轮快照一并保留。

**2026-10-23 08:37 全局输入重审计**：旧成功页覆盖 654,889/678,715（宽松身份）= 96.49%；
缺页对旧图影响为 PR 质量 0.704%、出边 0.016%、入边 0.204%，较 10-22 的 4.94%/19.83%/
2.20% 大幅收敛。审计新增/刷新 `global_pagerank_input_audit_20261022.json`、
`link_graph_missing_sources_20261022.tsv`（23,826 行）和 `link_graph_missing_aliases_20261022.tsv`
（442 行）。据此生成 602 条定向补抓清单并重试：579 条处理完，新增有效页 0、边 0；
25 条为 ims/scg/ds timeout，判定不可恢复。有效 URL 统一口径：旧成功页 ∪ 当前 done =
774,069；含重定向别名 = 782,614；所有登记身份 = 1,010,909。未重算 PageRank。

**2026-10-23 09:13 人工复核收口**：用户逐条复核临时 TXT，证据显示 ims/scg/ds 三站直连、
代理、内网 DNS 均失败，0/25 通过；结论入库后临时 TXT 已按用户要求删除。工作库已将这 25 条
由 pending 改为 failed（note 追加 `manual_review_unreachable_20261023`），当前状态为
done 728,541 / failed 12,743 / pending 10,157 / redirect 11,290 / skipped 226,425；
checkpoint 完成，新快照 `backup/full_graph_progress_20261023_0913.sqlite`，`quick_check=ok`。

**2026-10-23 09:20 PageRank 就绪演练（只读、不写库）**：当前工作图 989,156 个 URL，
重定向折叠后 977,866 个代表节点；29,707,226 条原始边去重后 29,686,610 条，折叠 11,290 个别名。
幂迭代 79 轮收敛（tol 1e-8，22s），峰值内存 1,731,080KB；ΣPR=977,866（恒等式成立），
悬挂节点 263,259（26.92%），最高 1% 节点占 64.18%。输入覆盖旧 PR 质量 99.296%，
缺口 0.704% 且主要是旧出度为 0 的页面。结论：可以开始算全局 PageRank；新结果另起文件名，
不覆盖旧 `pagerank.csv` / `pagerank_full.csv`。

**2026-10-23 10:21 pending 收尾与全局 PageRank 完成**：从 09:13 断点（pending 10,157）继续装载剩余队列，
先发现并修复了 WSL 本地 DNS 失效：Windows 校园 DNS（10.3.3.3）对 `law/portal/app/shjs/cdblp/jjll/gsai`
给出可连的 10.21.35.57，而 `yjsy/se/rdcy-sf/ssps/gonghui/www.rbs/acgo` 的 10.21.1.123 是通配假地址。
新增 5 条显式映射到 `工具/campus_hosts.tsv`；本轮曾临时把 `law` 间隔设为 0.15s 以清队列，
收口后已从 `HOST_INTERVAL_OVERRIDE` 撤掉，恢复按历史响应/ramp 的礼貌调度。对 585 条可连 pending 做不跟随跳转的探测：252 条 200、165 条站内 302、
75 条外站 302、84 条 5xx/超时、1 条 404；200 与站内 302 用 `--seeds-only --requeue-seeds` 分批补抓，
外站跳转和明确 HTTP 错误保留 URL 行、标为 failed，不再跟随微信外链空转。
最终 `done 738,195 / failed 13,883 / pending 904 / redirect 11,678 / skipped 227,006`，
`url 991,666 / page 738,195 / link 29,870,168`，`quick_check=ok`；较 09:13 净增成功页 9,654，
link +162,942。剩余 904 条台账在 `crawler/data/logs/pending_remaining_20261023.txt`。
重审计覆盖 661,308/678,715 = 97.44%，图影响 PR 0.49% / 出边 0.02% / 入边 0.12%。
新全局 PageRank：991,666 URL → 979,988 代表节点，29,849,459 条去重边，折叠 11,678 个别名；
79 轮、17.4 秒，ΣPR=979,988，悬挂节点 262,175（26.8%），输出
`crawler/data/pagerank_global_20261023.csv`（991,666 行）。旧 `pagerank.csv` / `pagerank_full.csv` 未覆盖。
存档 `backup/full_graph_progress_20261023_1019.sqlite` 与 `backup/full_graph_pagerank_20261023_1023.sqlite`。

### 93.11 收尾瘦身（2026-10-23）

- 删除同族中间快照：`full_graph_progress_20261022_2340`、`full_graph_progress_20261023_0151`、
  `full_graph_progress_20261023_0234`、`full_graph_progress_20261023_0913`、
  `full_graph_progress_20261023_0948` 与 `backfill_20261021_2337`，合计约 11.47GiB。
- 保留当前与上一版：`full_graph_pagerank_20261023_1023` / `full_graph_progress_20261023_1019`，
  以及补抓库最终快照 `backfill_20261022_1235_final` / 上一版 `backfill_20261021_2343_stop`。
- 删除前验证：上一版快照 991,666 个 URL 在当前库中缺失 0 个。
- 旧入口 `项目文档/全过程记录.md` 与 `/tmp/全过程记录.orig.md` 已删除；正文均在当前拆分目录内。
- 未删除任何交付 CSV、原始 HTML、`backup/20261021-corrupt/` 或最新两版数据库快照。
