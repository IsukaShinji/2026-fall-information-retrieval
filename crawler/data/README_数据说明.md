# `crawler/data/` 数据说明（先读这个）

## 目录结构（2026-10-22 12:53 当前状态）

```
crawler/data/
├── crawl.sqlite            # 符号链接 → 本轮补抓库（不是旧全量库，见下方警告）
├── pages.csv               # 作业1 交付表（10-04 21:42 导出，全量 711,025）
├── pages_with_aliases.csv  # 交付表 + 重定向别名（719,611）
├── pages_index.csv         # 作业2 建倒排用（去重去噪 468,851）
├── pagerank.csv            # 作业3 交付表（旧全量语料，10-16；尚未纳入 10-21 补抓页）
├── pagerank_full.csv       # PageRank 全库留档（旧全量语料，10-16）
├── pagerank_global_20261023.csv # 10-23 当前工作库全局重算（991,666 行，四列）
├── backfill_pages_with_aliases.csv  # 10-21 中途补抓页（94,308 行，含重定向别名）
├── coverage_ta2026.csv     # 10-21 中途覆盖明细（753,315 行）
├── backfill_pages_with_aliases_20261022.csv  # 10-22 最终补抓导出（376,497 行，覆盖审计用）
├── coverage_ta2026_final.csv  # 10-22 最终逐条覆盖明细（753,315 行，99.95%）
├── quality_report.txt      # 权威口径（每次重导后刷新）
├── README_数据说明.md       # 本文件
├── html/                   # 526k 份原始 HTML（内容寻址）
├── logs/                   # 只留最近一次重导的日志；历史见 logs/archive/*.tar.gz
└── backup/                 # 人工冻结区：过期报告 / 交付留档 / 事故证据（不参与自动轮换）
```

## ⚠ 2026-10-23 10:21 数据状态（先读）

> **2026-11-01 当前环境**：`/tmp/crawl_work` 已丢失，`crawler/data/crawl.sqlite` 当前是断链；下方数字是 10-23 最后已验证状态。恢复须按《对话操作手册》§7 并经用户确认；不要自行重建。两版 10-23 快照经只读检查 `quick_check=ok`。

> **2026-11-14 作业 3 索引状态**：最终索引与双 run 不在本目录，而在 WSL ext4 的 `~/search3_work/`：`full_index_v2/full_index_544615_simhash.sqlite`、`deliverables_v3_20261114_final/run_A.xlsx`、`run_B.xlsx`（B0）。LTR 候选保留在 `deliverables_v3_20261114_ltr/`，因 2025 未跑赢 B0 未采用。这些是持久化位置，不在 `/tmp`；不要删除或覆盖。详见 `项目文档/主要结果.md` §11。

**10-23 最后已验证工作库已完成 pending 补抓与全局 PageRank 重算。**
`done 738,195 / failed 13,883 / pending 904 / redirect 11,678 / skipped 227,006`，
`url 991,666 / page 738,195 / link 29,870,168`，`quick_check=ok`，WAL 已 checkpoint。
新 PageRank 写入 `pagerank` 表并导出 `pagerank_global_20261023.csv`（991,666 行，四列）；
旧 `pagerank.csv` / `pagerank_full.csv` 未被覆盖。补抓后快照
`backup/full_graph_progress_20261023_1019.sqlite`、含 PR 快照
`backup/full_graph_pagerank_20261023_1023.sqlite`。剩余 904 条 pending 台账见
`logs/pending_remaining_20261023.txt`；它们主要是死站、登录墙或外站跳转，未删除任何库内行。

以下 02:34 段是补抓前的历史断点，保留作过程证据。

**当前 `crawler/data/crawl.sqlite` 不是旧的全量权威库。** 2026-10-22 23:49 起它指向
`/tmp/crawl_work/crawl.sqlite`（原 `/home` 挂载在本容器只读，无法继续写原路径）。内容是补抓库 +
本地 HTML 离线重建 + 定向补链后的工作库：
`done 728,541 / failed 12,743 / redirect 11,290 / skipped 226,425 / pending 10,157`，
`url 989,156`、`page 728,541`、`link 29,707,226`，进程已停止，`quick_check=ok`。
断点快照：`backup/full_graph_progress_20261023_0913.sqlite`（2.4GB）。
34,720 条联网补链清单只剩 23 条 pending（ims/scg/ds 死站 timeout）；**尚未重算全局 PageRank**。

2026-10-23 08:37 全局输入重审计：旧成功页覆盖 654,889/678,715（宽松身份）= 96.49%；
缺页对旧图影响为 PR 质量 0.704%、出边 0.016%、入边 0.204%。剩余 602 条已重试，
579 条处理完且新增有效页/边均为 0，25 条为死站 timeout；**仍未重算全局 PageRank**。

2026-10-23 全局 PageRank 就绪演练（不写库）：989,156 URL → 977,866 代表节点、
29,686,610 条去重边，79 轮收敛（22s），峰值内存 1.73GB，ΣPR 恒等式成立。
可以开始计算；新结果必须另起文件名，不能覆盖旧 `pagerank.csv` / `pagerank_full.csv`。

今晚旧全量库（约 2.79GB、947,419 条 URL，曾支撑 `pages.csv` 与 10-16 的 PageRank）在 `fastdata` 移库/重启过程中损坏；
损坏现场保留在 `backup/20261021-corrupt/`，**绝对不要删除**。排查记录：WSL 虚拟盘 `debugfs lsdel` 为 0 个已删 inode、
仓库内无完整副本、未执行 `wsl --shutdown`；Windows 卷影副本尚未在管理员权限下检查。当前不能声称旧库可恢复。

**仍然完好的旧成果**：`pages.csv`（711,026 行含表头）、`pages_with_aliases.csv`（719,612 行）、
`pages_index.csv`（468,852 行）、`pagerank.csv`（711,026 行）、`pagerank_full.csv`（947,420 行）以及 `html/`。
旧 `pages.csv` / 标题 / HTML 可用于既有交付；**但旧库的完整链接图已丢失**，不能用当前补抓库直接重算全站 PageRank。

| 文件 | 状态 | 说明 |
| --- | --- | --- |
| `crawl.sqlite` | 10-23 工作库 | 738,195 done / 29,870,168 link；已完成补抓、全局 PageRank；不是旧全量库 |
| `backup/full_graph_progress_20261022_2340.sqlite` | 23:49 断点 | 2.2GB，`quick_check=ok`，用于续跑/恢复 |
| `link_graph_refetch_remaining_20261022.txt` | 待补清单 | 剩余 34,720 条显式 URL（news1 31,666、rkyj 2,258） |
| `backfill_pages_with_aliases_20261022.csv` | 10-22 导出 | 376,497 行，补抓成功的页面 + 重定向别名 |
| `coverage_ta2026_final.csv` | 10-22 审计 | 助教 JSON 753,315 条的最终逐条明细；宽松覆盖 99.95% |
| `pagerank_global_20261023.csv` | 10-23 全局重算 | 991,666 行，四列；ΣPR=979,988；旧交付未覆盖 |
| `backup/backfill_20261022_1235_final.sqlite` | 最终快照 | 1.1GB，`quick_check=ok`，sha1 `9a04bb63…` |
| `backup/backfill_20261021_2343_stop.sqlite` | 10-21 快照 | 316MB，`quick_check=ok`，sha1 `b663f097…` |
| `backup/backfill_20261021_2337.sqlite` | 稍早快照 | 291MB，`quick_check=ok` |
| `crawl.sqlite.slow_backup` | 补抓库旧快照 | **不是旧全量库**；只是本轮补抓的上一版，勿误认 |

**规则不变：不要删除 `backup/20261021-corrupt/`；不要用一个残缺库静默覆盖 `pages.csv` / `pagerank.csv`。**

> **补抓库的自检口径（2026-10-22 收尾确认）**：`backfill_20261022_1235_final.sqlite` 只有
> `host_state/link/link_ext/page/pagerank/run/url` 等表，**没有旧全量库的 `page_meta` / `page_alt`**。
> 因此 `python3 工具/audit_data_full.py --quick --db crawler/data/backup/backfill_20261022_1235_final.sqlite`
> 会在 B 段报 `no such table: page_meta` 退出；这是 schema 不同，不是补抓库损坏。补抓库只查
> `pragma quick_check` 与 `url` 状态计数；`python3 -m crawler.smoke_test` 已实测 **61/61 通过**。

> **URL 总量口径**：成功页面 **774,058**（旧 711,025 + 新 done 63,033）；成功页 + 新别名 **782,864**；
> 含旧别名 **786,507**；所有登记身份（含 failed/pending/skipped）**1,013,764**。
> 当前 `pagerank.csv` 仍只覆盖旧 711,025 个成功页面，新页面尚未并入。

### 历史口径（2026-10-04 旧全量库，保留作过程证据）

旧库当时为 `crawl.sqlite` 2.78GB：711,025 done / failed 27,987 / redirect 8,586 / skipped 198,063 / pending 1,758。
`crawl.sqlite.slow_backup` 当时是旧全量库的"上一个版本"；**10-21 事故后这两个文件已不再对应当前状态**。

> ⚠ 删过的东西（勿再来问）：`bak-20260927` / `prev-2141` / `slow_backup`(旧的那份) / `repo-20260928-1845` /
> `repo-2011` / `repo-2208` / `repo-2257` 七个整库快照 + 10 个 `pages*.csv.bak-*` + 2 个残留 `-shm.old`/`-wal.old`，
> 共 19 个文件、**14.61GB**（§65）。**2026-10-04 22:03 又删了一批**：`backup/crawl.sqlite.repo-0929-1333`（2.71GB，上上个版本）、
> `backup/pages{, _with_aliases}.csv.bak-20260928b`（192MB，旧交付表）、`backup/near_dup_*.stale-20260926.*`（7.6MB，作业 2 旧扫描），
> 合计 **2.91GB** —— 删前逐个验过覆盖关系（各差集**缺 0 条**），明细与判据见 `backup/README.md`。
> **2026-10-04 22:10 再删一件**：`backup/pages_index.csv.bak-in_degree0-20260928`（57.4MB）—— 作业 2 建倒排的
> **过期派生表**（`in_degree` 整列 0），用户明示"作业 2 的尝试也删了"。删前验过 URL 覆盖（缺 0 条，§63）。
> 事故的守门人是审计 I 段（`max(in_degree)==0` 直接报 BAD），不再依赖实体文件；`prune_backups.py` 的
> `PROTECT_RE`（`in_degree0`）保留为规则，当前无文件命中。

判定当前连接的是哪个库（**用 `test -e`，别用 `test -L`** —— 文件不存在时
`test -L ... && A || B` 会走进 `B` 报"是真文件"，是假阳性，笔记 §45.5 踩过）：

```bash
python3 -c "import sqlite3;c=sqlite3.connect('file:crawler/data/crawl.sqlite?mode=ro',uri=True);\
print(c.execute('select state,count(*) from url group by state').fetchall())"
# 2026-10-21 停机时应为：
# [('done', 91829), ('failed', 3476), ('pending', 144487), ('redirect', 2479), ('skipped', 21722)]
```

若想看旧全量库的历史口径，只能查 `项目文档/主要结果.md` §4；**旧库文件本身已损坏，已不能再用这条命令读出旧状态。**

## 2026-10-04 重导（标题修正落地）

`page_cms_title` 修好乱序映射 bug 后（`项目文档/全过程记录/04-第二轮深挖与爬虫收口.md` §67），用 `工具/apply_page_meta.py` 重导了全部交付物
（§68）。两个要点：

- **交付口径**：有标题 **703,219** / 空标题 **7,104**；标题兜底 **200,603** 条 =
  页面内 CMS 模板 **107,093** + 入链锚文本 80,051 + h1 13,459。
- **旧的 09-29 交付物**留在 `backup/pages.csv.bak-20260928b` / `backup/pages_with_aliases.csv.bak-20260928b`。

重导是在 `/tmp` 的 **ext4 副本**上算完再搬回来的（`--db` / `--out` 两个新参数）——因为仓库主库在 9p 上，
`best_anchor` 那条 SQL 会被优化器选成"扫索引 + 每条边回表"，2,791 万次随机读会把宿主机拖死（§68.2）。

## 抓取期主库会临时搬到 ext4（现在的目标是 `~/crawler_temp`）

只要 `crawler/.fast_data` 存在，`crawler.run` 启动时会把主库搬到**标记文件里写的那个目录**
（2026-10-04 起是 `~/crawler_temp`，之前是 `/tmp/ruc_crawl_data`）—— E: 盘 9p 的写延迟是
ext4 的 **43 倍**（实测 17 页/s / p50 2102ms vs 739 页/s / p50 37ms，§27），仓库里留**符号链接**。

为什么不再用 `/tmp`：`/tmp` 与 `~/` 同在 `/dev/sdd`（ext4）但**开机即清空**，抓取中途重启会连
`-wal`/`-shm` 一起丢，最坏回退到 `slow_backup`（3 小时前的保险副本）。换目录只要改标记文件内容
（**标记内容优先于 `RUC_FAST_DATA_DIR` 环境变量**，见 `crawler/fastdata.py: fast_dir()`）。

收尾必须搬回来：

```bash
python3 工具/restore_data_from_fast.py --keep-backup
```

**别把权威库只留在快速盘**（不管它在 `/tmp` 还是 `~`）。
长收尾命令请用 `setsid nohup ... &` 后台跑，别在被打断的轮询里等（§45.5）。

## 交付物（2026-10-04 21:42 重导）

| 文件 | 行数 | 用途 |
| --- | --- | --- |
| `pages.csv` | **711,025** | **作业 1 交付表格**：`url,title`，UTF-8 BOM（CRLF 行尾）。全量，一行不删 = 覆盖助教 URL 集合的凭证；空标题 **7,107**（1.00%，10-04 21:42 重导后实测） |
| `pages_index.csv` | **468,851** | **作业 2 建倒排用**：列 `url,title,content_sha1,bytes,in_degree`。按 content_sha1 **全局**去重（跨主机、跨 URL 折叠成 1 条代表）+ 剔除 soft404/login/shell。`in_degree` 非零 **464,644** 行、最大 **161,695**；`in_degree` = **站内入度**（`link` 表里不同 src 数，与 PageRank 无关；2026-09-28 修复过"误取自空 `pagerank` 表、整列为 0"，见笔记 §49.2） |
| `pages_with_aliases.csv` | **719,611** | `pages.csv` 追加重定向源别名（+8,586） |
| `pagerank.csv` | **711,025** | **作业 3 交付物**（2026-10-16 生成）：`url,pagerank` 两列，UTF-8 BOM，**URL 集合与顺序 = `pages.csv` 逐行一致**。PR 由**全库图**算出后按 `pages.csv` 裁剪。生成：`python3 工具/make_pagerank_deliver.py`；sha1 `cbb2839f03c45091a3a5c947cfc96685d7773446` |
| `pagerank_full.csv` | **947,419** | 全库版（`pagerank` 表的直接导出）：`url,pagerank,in_degree,out_degree`，含 failed/pending/重定向别名。生成：`python3 -m crawler.run --pagerank --pagerank-out crawler/data/pagerank_full.csv` |
| `quality_report.txt` | — | 三口径 + 标记统计 + 兜底来源（**权威口径，2026-10-04 21:42:09**） |
| `backup/final_report.txt` | — | 抓取全局报告（状态分布 / Top 主机 / 入度 / 编码 / 乱码抽查）。**停在 09-27 23:57，已被 `quality_report.txt` 取代**；下次抓取由 `工具/auto_full_crawl.py` 重新生成到顶层 |
| `html/` | 约 525,855 文件 / **约 20GB** | 原始 HTML 字节，按 `html/<sha1[:2]>/<sha1>.html` 内容寻址。体积由库内**唯一内容字节和 20.0GB** 推算（⚠ 含重复 URL 的 `sum(content_bytes)` 是 **26.3GB**，别拿它当磁盘占用） |

口径（三份 CSV 的实际行数，10-04 21:42 导出）：抓取 URL **711,025** / 唯一内容 **526,886** / 可检索文档 **468,851**。
CSV、`quality_report.txt` 与权威库三者一致（本次已重导对齐）；唯一未归零的是 `pending` 1,758 条死站（笔记 §73）。

**⚑ 2026-10-15 21:00 交付物修复（笔记 §84 / `项目文档/主要结果.md` §5.3）**：`pages.csv` 曾在 **10-09 21:22 被 Excel 打开后保存**，
**9 条**以 `-` 开头的标题被当公式变成 `#NAME?`、**1 条 `00017`** 丢了前导 0（文件小 391 字节）。
已用「`pages_with_aliases.csv` 前 711,025 行等价重建 + 逐行 URL 同位断言」修好，
复检后 **711,025 行 / 唯一 711,025 / 空标题 7,107 / 与 `pages_with_aliases.csv` 交叉比对 0 处不一致**，
大小回到 **95,655,567 字节**。**损坏版全量留档 `backup/pages.csv.excel-corrupted-20261009.full`**。

**交付物校验和（2026-10-15 21:00，改文件请同步更新）**：

```
73b7e5aa1122df3b372d9f277777700a7ba4a134  pages.csv              95,655,567 B
baa9bb3f9500e546f17eacff2a265265b09c92f1  pages_with_aliases.csv 96,780,073 B
2d8cc69e80b898a38d2702e21df1cc9470463572  pages_index.csv        87,304,050 B
```

⚠ **`python3 工具/apply_page_meta.py`（重导入口）本轮连试 3 次未跑完**：前两次被工具沙箱回收，
第三次进程活着却**空转 43 分钟零进度输出**（内存/页缓存/临时文件全静、CPU 空转）⇒ 已终止，原因待查
（疑似 SQLite 对该 `LEFT JOIN` 选了物化计划）。**下次重导前先把主库拷到 `/tmp`（ext4）并 `EXPLAIN QUERY PLAN` 确认。**

## 数据完好性（2026-09-28 23:24 第四轮收尾复核，详见 `项目文档/全过程记录/04-第二轮深挖与爬虫收口.md` §60.10）

- **磁盘 HTML**：库内 526,239 个 `content_sha1` → 文件**缺失 0**、大小不符 **0**；磁盘另有 **2 个孤儿文件**
  （`36,016 B` + `329,245 B`，早期重抓的旧版本，不删）。
- **悬空引用全 0**：`link.src/dst`、`link_ext.src`、`page/page_meta/page_alt.url_id`、`url.redirect_to`。
- **URL 卫生**：`canon` 非 http(s) **0** / 含控制字符 **0** / `host` 为空 **0** / 非 `ruc.edu.cn` 域 **0** / **`canon` 重复 0**。
- **抽样核对**：随机 200 页、共 **8,088 条边**，`dst` 集合 / 边数 `n` / 锚文本 / 站外 host 计数 **200/200 精确一致**。
- **`pages.csv` 的 URL 集合 = `done` 状态 URL 集合**（完全相等，0 增 0 删）。
- **`content_path` 是绝对路径**（`/mnt/e/.../crawler/data/html/d1/d1….html`），结尾一律是
  `html/<sha1[:2]>/<sha1>.html`（全表 0 例外）。**换机器/打包后前缀会失效**：下游请用 `content_sha1`
  自己拼相对路径，不要直接用 `content_path`。
- **`page_meta.n_links` 是页面 `<a>` 标签的原始个数**（含 javascript:/mailto:/自链，去重前），
  **不等于** `link` 表里该页的边数（那是"站内 + 规范化 + 去自环 + 按 dst 合并"后的结果）。两者不等是正常的。
- **`host_state` 605 行 vs 发现主机 625 个**：20 个 host 只发现了 URL、从未真正抓到（因此没有 robots 记录）。
- **`run` 表**有 3 行 `finished_ts` 为空（run 18/19/20），是中断运行的留痕；**当前没有任何爬虫进程在跑**。
- **「8 万镜像 / 1 万多有问题」这个说法**：核查后本质是**冗余 URL** —— 710,323 抓取 − 526,239 唯一内容 = **184,084 条**
  （同内容挂在多个 URL 下）；标记 soft404 **25,161** / login **459** / shell **64,076** / generic_title **283,700**。
  **`pages.csv` 故意保留全量**（覆盖率凭证），**`pages_index.csv` 已去重去噪**。详见笔记 §49.1。
  （2026-10-04 21:42 口径：711,025 抓取 − 526,886 唯一内容 = **冗余 184,139 条**；soft404 25,161 / login 462 /
  shell 64,085 / generic_title 283,755。）
- 旧 index（`in_degree` 全 0 的版本）**已于 2026-10-04 删除**（作业 2 未开跑；要重导按本文件"报告怎么复现"）。
- 近重复的旧扫描（09-26 `stale`）**已于 2026-10-04 删除**（作业 2 尚无明确要求；要用时 `工具/near_dup.py` 重算）。

## 报告怎么复现

```bash
# 全局报告（--skip-export 必须带！crawler.run --export 只有原始 <title>，会冲掉兜底标题）
python3 工具/finalize_crawl.py --elapsed-hours 12.8 --rounds 6 --skip-pagerank --skip-export
# 语料质量报告 + 三份 CSV
python3 工具/apply_page_meta.py
```

## 已知的"还没做"

- **四个站的翻页长尾已核验到底（§60.9 / §64）**：`rdcy` / `rkyj` / `marx` / `www.imi` 的翻页链路
  都已经走到**站点自己声明的最后一页**，缺口定性为**入口差异**、非我方漏抓（五条依据见 §60.9）。
- ~~还有 33 个二级域名没拿下~~ **2026-09-29 已全部清盘**：213 个「有 URL 但 done=0」的 host
  逐个实测完毕，**0 个可达，不重抓**。清单见 `crawler/待人工核验host.txt`（"已清盘"版；2026-10-15 由仓库根目录移入，§83，
  含 8 类排除依据），过程见 `项目文档/全过程记录/04-第二轮深挖与爬虫收口.md` §63。2026-10-04 又用 `requeue_retry.py` 把这类死站
  （零成功主机 + 非 404 失败）挂回队列重试了一轮，**净救回 671 页**，剩下的 1,758 条收工（§73.4）。
- **PageRank 已算（2026-10-16，作业 3；注意这是旧全量库结果）**：`pagerank` 表 **947,419** 行（= 旧 `url` 表行数）。
  **2026-10-21 补抓页尚未纳入，且旧库已损坏；要统一重算必须先恢复旧库或重建全站链接图，不能直接拿当前补抓库算。**
  站内图：原始边 **28,592,953** 条 → 重定向折叠 **8,586** 个别名、去重去自环后 **28,576,874** 条；
  **938,833** 个代表节点；悬挂节点 **255,294**（27.2%）；**79 轮**迭代收敛（tol 1e-8，端到端 **63s**，其中迭代 22.7s）。
  Brin98 归一化下 **ΣPR(代表) = 938,833 = 代表节点数**（审计里有这条恒等式，见 `工具/audit_data_full.py` D 段）。
  PR 范围 **0.241484 ~ 6602.181603**（最高是 `http(s)://www.ruc.edu.cn/`），最高 1% 节点占 **63.5%**（重尾，符合预期）。
  ⚠ 别拿 `pagerank.csv`（两列交付物）去跑 `--pagerank-out`，那条路径写的是 `pagerank_full.csv`。
- **近重复停在旧语料**：`content_fp` 302,131 行 / `near_dup` 75,104 行，只覆盖旧内容；
  按现在的 **526,886** 份唯一内容算，**缺 224,755 份**。旧的 09-26 产物**已删**（2026-10-04）；
  重算只需 `python3 工具/near_dup.py`（指纹缓存 `/tmp/ruc_near_dup/fp.sqlite` 重启即失效，会从头算）。
- 非 HTML 资源 **一个字节都没下**：`ctype:*` 共 **123,123** 条 —— `x-download` 51,911（期刊站
  EndNote/BibTeX/RIS 引用导出，实测纯文本、无检索价值）· jpeg 34,849 · pdf 11,113 · doc 5,885 ·
  docx 5,876 · png 3,237 · js/css 5,175 等。爬虫用 `stream=True` 只读响应头，`Content-Type` 不在
  `{text/html, application/xhtml+xml}` 就 `mark_skipped(id, 'ctype:<mime>')` 后立即返回，不读 body。
  另有一批**按 URL 形态就判掉**的静态资源 / 附件：`junk_url` **53,038** 条（第四轮新加的两道入队闸门，§60.1/§60.7）。
  库里只有 URL + MIME（`url.note`），`html/` 里 100% 是 `.html`，附件 URL 无任何 `page` 行。
  缺口：**没记 HTTP 状态码**（`mark_skipped` 不写）也**没记 Content-Length**，回补前无法预估体积。
  真要回补只需按 `note like 'ctype:application/pdf'` 过滤重取，不必重爬（笔记 §23/§45.3）。
- **`final_report.txt` 未跟随重导**（仍是 09-27 23:57 那版，已挪进 `backup/`）；**权威口径请用 `quality_report.txt`**。
- **助教最终 URL 集合已于 2026-10-22 完成核对**：`ruc_urls2026.json` 共 753,315 条，宽松覆盖
  **752,973 / 753,315 = 99.95%**，仅余 342 条 failed/skipped，没有未处理 URL。逐条明细在
  `coverage_ta2026_final.csv`。复现命令：
  `python3 工具/audit_ta_coverage.py --json 作业要求/作业1爬虫要求/ruc_urls2026.json --done-csv crawler/data/pages_with_aliases.csv --done-csv crawler/data/backfill_pages_with_aliases_20261022.csv --out crawler/data/coverage_ta2026_final.csv`。
- **⚠ 补抓表标题口径**：`backfill_pages_with_aliases_20261022.csv` 的标题来自新库原始 `page.title`，没有经过 10-04 的 CMS 修复。
  与旧 `pages_with_aliases.csv` 的同 URL 重叠 309,601 条，其中 71,121 条标题不同（多为新库只剩站点名或空标题）；
  补抓表另有 15,656 个空标题。该文件用于覆盖审计是可靠的，但合并语料时**同一 URL 必须优先使用旧表标题**，
  新表标题只用于旧表没有的 66,896 条新 URL。详见 `项目文档/主要结果.md` §9.5。
- **342 条缺口已于 10-22 二次现场探测**：55 条表面 200 HTML 的全是 CAS/邮箱登录、文库列表或错误页，没有目标正文；
  其余为空响应、404、502、非 HTML 等。因此没有可回填正文，覆盖率维持 99.95%。
  342 条明细表已于 2026-10-23 按用户要求删除；结论与探针脚本仍保留。

原始数据一律**只增不删**：`url`/`page`/`link`/`link_ext`/`host_state` 列结构没改过，
原始 `<title>` 仍在 `page.title`，兜底标题只写在 `page_alt.title_alt`。

## 其它目录

| 路径 | 内容 |
| --- | --- |
| `html/` | 去重后的原始 HTML，256 个 sha1 前缀分桶，**526,239 份 / 21.5GB**（2026-09-29 全量审计：磁盘缺失 0、大小不符 0） |
| `logs/` | 只留最近一次重导/修复的日志（见 `logs/README.md`）；09-24~09-29 的 98 个历史日志与 `html_tmp_interrupted/`（10 个原子写残件，**已核验正式 `.html` 都在**，§66.1）已打进 `logs/archive/2026-0924-0929-logs.tar.gz`（§70） |
| `backup/` | 人工冻结区：老库快照 / 旧交付物 / 事故证据，**不参与自动轮换**；2026-10-23 已按“当前+上一版”人工瘦身（见 `backup/README.md`） |
