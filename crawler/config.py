"""全局配置：所有可调参数集中在此，调参不需要改代码、更不需要重爬。"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
# 命名约定：目录与文件名一律 ASCII 英文，避免打包解压与跨平台工具链的中文乱码；
# 中文说明放在各文件首行 docstring 和 README 的文件表里。
DATA_DIR = BASE_DIR / "data"
HTML_DIR = DATA_DIR / "html"
CRAWL_DB = DATA_DIR / "crawl.sqlite"
GRAPH_DB = DATA_DIR / "graph.sqlite"   # 预留：当前单库设计用不到，见 README
LOG_DIR = DATA_DIR / "logs"

# ---------------------------------------------------------------- 数据库放在哪个盘
# 实测（同一份 315MB 库、同一段写库代码、32 线程纯写库，笔记 §27）：
#   ext4(/tmp) 739 页/s（p50 37ms）  vs  E: 盘 9p  17 页/s（p50 2102ms）= 43 倍
# 现场 17 页/s 的瓶颈 100% 是 9p 的写入延迟（一次小 IO 往返几十毫秒，而 SQLite 一页
# 要写几十条语句），所以主库改放 /tmp；交付物 CSV、报告、HTML 仍留在仓库目录。
# 启用：在 crawler/ 目录下放一个 `.fast_data` 标记文件（内容可写别的路径；见 fastdata.py）。
# 2026-10-04 起标记写的是 `~/crawler_temp` 而不是 /tmp —— /tmp 会被 WSL 重启清空（§71）。
FAST_DATA_DIR = Path(os.environ.get("RUC_FAST_DATA_DIR", "/tmp/ruc_crawl_data"))
FAST_DATA_MARKER = BASE_DIR / ".fast_data"

# SQLite 调参：cache_size 用 KiB（负数表示字节数的相反数），mmap 见笔记 §27 的实测表
DB_CACHE_KIB = 131072             # 128MB 页缓存（9p 上实测 17 -> 30 页/s）
DB_MMAP_BYTES = 1 << 30           # 1GB mmap，少走一次系统调用
# 0 = 关掉自动 checkpoint。**注意**：9p 上关掉是划算的，但在 ext4 上关掉会让 WAL 涨到
# 十几 GB（2026-09-25 实测：跑了 1 小时 WAL = 15GB，速率从 40 掉到 32 页/s）。
# 所以默认给一个上限：约 80MB（20000 页）折一次，成本可忽略。
DB_WAL_AUTOCHECKPOINT = 20000

# ---------------------------------------------------------------- 校园网内网 DNS 覆盖
# 背景：部分 *.ruc.edu.cn 站点的公网 CDN 对非校内来源直接返回「vpn提示」403（例
# news1/www1），只有解析到校园内网 IP（校园 DNS 10.3.3.3 给出的 10.21.x.x）才通；
# 而 WSL 的解析器是 8.8.8.8，永远拿不到内网地址。映射表放 工具/campus_hosts.tsv，
# 由 工具/campus_dns.py 在 socket 层覆盖（不改 /etc/hosts、不需要 sudo）。
# 这里是可选增强：文件不存在或导入失败都静默跳过，绝不影响抓取。
def _install_campus_dns() -> int:
    import sys as _sys
    tools = BASE_DIR.parent / "工具"
    if not (tools / "campus_dns.py").exists():
        return 0
    if str(tools) not in _sys.path:
        _sys.path.insert(0, str(tools))
    try:
        import campus_dns
    except Exception:
        return 0
    return len(campus_dns.MAPPED)


CAMPUS_DNS_MAPPED = _install_campus_dns()   # 生效的映射条数；0 = 未启用

# ---------------------------------------------------------------- 抓取范围
DOMAIN_SUFFIX = "ruc.edu.cn"      # 只抓该域及其子域

# ---------------------------------------------------------------- 并发与礼貌性
WORKERS = 32                      # 工作线程数
CONNECT_TIMEOUT = 5.0
READ_TIMEOUT = 10.0
MAX_REDIRECTS = 5
MAX_PAGE_BYTES = 5 * 1024 * 1024  # 单页上限，超过即截断丢弃
COMPRESS_HTML = False             # False = 直接存 <sha1>.html，双击就能看（方便核对抓到什么）
                                  # True  = 存 <sha1>.html.gz，省约 5.5 倍磁盘
MAX_LINKS_PER_PAGE = 5000         # 单页链接上限，防病态页面
MAX_DEPTH = 50                    # 链接深度上限（2026-09-28 由 12 -> 18 -> 24 -> 40 -> 50）。
                                  # 40 时 depth 41 又露出 1,551 条（仍是真文章页，每层约 1,200~1,600），
                                  # 深链未到头，故再放到 50；后面若仍每层稳定增长就说明是文章互链长尾。
                                  # 历史：12 曾误挡 13,749 条 depth 13~15 的真页面（§41.13/§45.1）。
                                  # 补抓 depth 13 后，depth 14/15 又新露出 10,235 条
                                  # （8,556 条是 HTML，抽样 43/45 为 200 且有正文；depth 15 至今 0 条 done）
                                  # —— 说明"每补一层又露一层"，卡在 12 永远不收敛。
                                  # 提到 18 是给新露出的层留余量；MAX_URL_LENGTH / MAX_QUERY_PARAMS /
                                  # SKIP_URL_PATTERNS 三道陷阱闸仍在，深度不是唯一的防线。
MAX_URL_LENGTH = 400              # URL 长度上限：只挡"新发现的链接"，不挡种子/重定向/补抓。
                                  # 库里现存 106 条 >400 字符的 URL（最长 4,558；89 条 done、0 条仍 skipped），
                                  # 所以原注释"实测最长 376"已过期，但该规则没有丢数据。
MAX_QUERY_PARAMS = 5              # 查询参数个数上限：挡"会话 id / 动态参数"类的无限 URL 空间
MAX_PAGES = 0                     # 单次运行最多抓多少页；0 = 不限（断点靠 URL 状态，不靠它）

# 已知无正文价值的 URL 形态（§31 实测：期刊站的引用导出接口与空壳检索页）。
# 这些 URL 照旧登记进 url 表（边也照记，PageRank 要用），但不入队抓取——
# 不加这道闸，补抓时会把 5 万次请求浪费在 BibTeX/EndNote 文件和空壳页上。
SKIP_URL_PATTERNS = (
    "getTxtFile.do",            # 引用导出：返回 BibTeX/EndNote/Ris 文本
    "fileType=",                # 同上（部分站用别的入口）
    # advancedSearchResult.do 不再跳过：2026-10-21 抽查 200/39,670B，标题“检索结果”，
    # 是助教清单里的真实页面；旧判断把它当空壳误拦了 7,356 条。
    "onlinePDF",                # 在线阅读器外壳
    "openfile?objid=",          # 附件直链外壳
    "{{",                       # 模板没渲染的占位符（如 {{custom_citation.url}}）——必然是垃圾
    "simpsearch.action",        # 文库站检索接口（结果页，非内容）
    "qkdown.action",            # 文库站下载接口
)
# 特例：`showArticleByLexeme.do?articleID=N` 带有效文章号时**是真正的论文页**
# （§41.8 实测：6/12 是真文章、约 45% 是软 404，且都是新内容）；只有 articleID
# 为空/缺失的才是空壳。所以它不放进"一律跳过"的清单，由 crawler._junk_url 单独判。

# 纯静态资源后缀（笔记 §60）。
# 现场：su.ruc.edu.cn 的 HTML 每次生成都把静态资源的 URL 加上"当前毫秒"的缓存串
# （`/static/js/jquery.appear.min.js?v=1759119737660`），一次页面抓取就产出 10~20 个
# **永不重复**的新 URL。这些 URL 抓下来 100% 被 content-type 判 skipped（白费一次请求），
# 但它们在队列里的优先级与正文页相同 → 几千条堵在队头，实测让 cmst 的 25,863 条
# 真页面干等 8 分钟、爬虫 0 页/s（2026-09-28 22:08~22:16）。
# 处理方式与 SKIP_URL_PATTERNS 一致：**节点和边照记**（图/PageRank 不受影响），只是不入队抓取。
# 只按 URL 的 path 后缀判，带不带查询串都一样。
STATIC_ASSET_EXT = (
    ".js", ".mjs", ".css", ".map",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg", ".webp", ".tif", ".tiff",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".mp3", ".mp4", ".avi", ".mov", ".wmv", ".flv", ".swf", ".m4a",
    ".zip", ".rar", ".7z", ".tar", ".gz",
)


# 附件类后缀（笔记 §60.7）：Office / PDF / 电子书 / 安装包。
# 与 STATIC_ASSET_EXT 同理——**登记 URL 与边、不下正文**（作业要的是网页语料，
# 项目文档/主要结果.md §3 的取舍表里本来就写了"不下 PDF/Office/图片附件"）。
# 现状：库里 `ctype:application/pdf` 10,889、`ctype:application/x-download` 51,911、
# `ctype:image/*` 三万多条，全是"抓下来才知道是附件"的白发请求；
# 2026-09-28 22:40 那次收尾更极端——剩下 3,044 条 pending 里 2,675 条是 doc/pdf/xls，
# 爬虫以 494 条/分钟的速度空转、`page` 一行不涨。
ATTACHMENT_EXT = (
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".wps", ".et", ".dps", ".rtf", ".caj", ".nh", ".kdh", ".epub", ".mobi",
    ".exe", ".msi", ".dmg", ".apk", ".iso",
)

BASE_HOST_INTERVAL = 0.1          # 每主机最小访问间隔（秒）
INTERVAL_FACTOR = 0.5             # 间隔 = max(BASE, FACTOR * 该主机平均抓取耗时)
                                  # 0.5 -> 快站约 0.1~0.125s/页，慢站自动放慢；
                                  # robots 的 Crawl-delay 优先，429/503 自动退避 30s
MAX_HOST_INTERVAL = 5.0
HOST_RAMP_PAGES = 2000            # 单主机抓满这么多页后，间隔开始缓慢上调（大站降速）
HOST_RAMP_MAX = 2.0               # 上调上限：最多把间隔翻倍
HOST_MAX_CONCURRENCY = 1          # 同一主机同时允许几个请求在飞（1 = 严格串行，礼貌性最强）
                                  # 注意这是"在飞请求数"，与 BASE_HOST_INTERVAL 是两回事：
                                  # 前者管并发，后者管两次访问之间的最小间隔，缺一不可
ROBOTS_CRAWL_DELAY_MAX = 10.0     # robots 声明的 Crawl-delay 上限，超过则按此值

# 仅用于 2026-10-21 助教清单补抓：剩余 4 万条集中在 9 个大站，单主机严格串行
# 会把 64 个 worker 中的大部分闲置。这里只对这 9 个站临时放宽到 4 个在飞请求，
# 仍保留每主机访问间隔；其他站维持 1。正常全站抓取不应启用这张表。
HOST_CONCURRENCY_OVERRIDE = {
    # 2026-10-22 链接图恢复：以下大站承担 13.7 万条补链中的绝大部分。
    # 仍保留每主机最小访问间隔，只把同时在飞请求数从 1 放宽到 4。
    "news1.ruc.edu.cn": 4,
    "cmst.ruc.edu.cn": 4,
    "jjll.ruc.edu.cn": 4,
    "qsyj.ruc.edu.cn": 4,
    "qbzl.ruc.edu.cn": 4,
    "xuebao.ruc.edu.cn": 4,
    "irm.ruc.edu.cn": 4,
    "g.ruc.edu.cn": 4,
    "rdcy.ruc.edu.cn": 4,
    "rkyj.ruc.edu.cn": 4,
    "g.ruc.edu.cn": 4,
    "peixun.ruc.edu.cn": 4,
    "www.imi.ruc.edu.cn": 4,
    "www.law.ruc.edu.cn": 4,
    "law.ruc.edu.cn": 4,
    "cjjc.ruc.edu.cn": 4,
    "wenku.ruc.edu.cn": 4,
}

# 2026-10-22 高峰期定点补抓：rdcy / rkyj 两站占剩余助教缺口 92%。
# 仅覆盖这两站的“大站历史页数 ramp”，仍保留 robots 下限、响应时间自适应、
# 429/503 退避和连续失败熔断。正常全站抓取不应启用。
HOST_INTERVAL_OVERRIDE = {
    # 2026-10-22 链接图恢复：历史页的旧平均耗时不应把本轮永久压到 1 页/s。
    # 0.10~0.15s 仍对应每主机 7~10 QPS 的上限；robots/429/5xx 退避继续生效。
    "news1.ruc.edu.cn": 0.15,
    "cmst.ruc.edu.cn": 0.10,
    "jjll.ruc.edu.cn": 0.15,
    "qsyj.ruc.edu.cn": 0.15,
    "qbzl.ruc.edu.cn": 0.15,
    "xuebao.ruc.edu.cn": 0.15,
    "irm.ruc.edu.cn": 0.15,
    "g.ruc.edu.cn": 0.15,
    "rdcy.ruc.edu.cn": 0.15,
    "rkyj.ruc.edu.cn": 0.10,
}

HOST_FAIL_LIMIT = 5               # 连续失败达到该值 -> 主机熔断
HOST_COOLDOWN = 300.0             # 熔断冷却时间（秒）

# GIL 默认切换间隔 5ms：几十个"IO 刚回来就要抢 GIL 继续跑 Python"的线程下，
# 每次重获 GIL 可能等满一个切换片。缩到 1ms 在 32 线程现场实测 -32%（笔记 §25.4）。
# 0 = 不改动系统默认值。
GIL_SWITCH_INTERVAL = 0.001

# ---------------------------------------------------------------- 重试
MAX_ATTEMPTS = 3                  # 含首次
RETRY_BACKOFF = (1.0, 5.0)        # 第 2、3 次重试前的等待秒数

# ---------------------------------------------------------------- 批量提交
BATCH_PAGES = 50                  # 每 N 页提交一次事务
BATCH_SECONDS = 10.0              # 或每 T 秒提交一次

# ---------------------------------------------------------------- 身份与版本
USER_AGENT = "RUC-IR-CourseBot/0.2 (+course project; contact: huanghaobo314159@ruc.edu.cn)"
TLS_VERIFY_FALLBACK = True        # True = 遇到证书错误（SSLError）时，对该主机回退为不校验证书再试一次。
                                  # 依据（2026-09-28）：www.ccrl.ruc.edu.cn 首页 200、31KB、87 个链接，
                                  # 但证书链有问题，默认校验直接 SSLError → 该站我们 0 页。
                                  # 只影响 TLS 校验，不改变抓取范围、礼貌性和内容判定。
NORM_VERSION = 1                  # URL 规范化规则版本
FETCHER_VERSION = 2               # 抓取/解析逻辑版本，用于局部重爬
                                  # 1 -> 2：补上 JS/meta 跳转壳页的出边、清洗图标字体私用区字符
                                  # 改了抽取逻辑就 +1，之后用 --recrawl-version <新版号> 把旧页重抓

# 规范化开关：默认全部关闭。
# 理由：排序/剔除查询参数会让 canonical 指向另一个资源甚至 404；宁可让同一页
# 以多个 URL 身份进入图（后续靠内容哈希与重定向折叠），也不要静默丢覆盖。
SORT_QUERY_PARAMS = False
DROP_QUERY_PARAMS: frozenset[str] = frozenset()

# ---------------------------------------------------------------- 日志
PROGRESS_EVERY = 50               # 每 N 页打印一次进度
PROGRESS_SECONDS = 30.0
