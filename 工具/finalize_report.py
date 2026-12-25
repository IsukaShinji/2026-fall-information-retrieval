#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
根据二次内容甄别结果，更新 URL 检查结果文件（CSV / JSON / Markdown 报告）。
修正“可访问-有内容”的笼统判定，增加“内容性质”维度与真实内容截选，
并补充网络配置说明。
"""
import csv
import json
from collections import Counter, OrderedDict

BASE = r"E:\大学学习\大三\大三第一学期\智能信息检索导论"
JSON_IN = BASE + r"\URL检查结果_342条_20261022.json"
ANALYSIS_IN = BASE + r"\工具\verify_46_analysis.json"
OUT_JSON = BASE + r"\URL检查结果_342条_20261022.json"
OUT_CSV = BASE + r"\URL检查结果_342条_20261022.csv"
OUT_MD = BASE + r"\URL检查报告_342条_20261022.md"

# ---------------- 46 条的人工最终判定 ----------------
K_REAL = "完整正文页"
K_REPORT = "报告落地页（全文在附件）"
K_LOGIN = "登录/认证页"
K_LIST = "列表/搜索结果页"
K_JSSHELL = "JS应用壳页（无正文）"
K_EMPTYSHELL = "空壳/异常页（无正文）"

EXC_EN_NADS = ("15 June 2023 — The 17th RUC Area Studies Forum organized by the "
    "National Academy of Development and Strategy, Renmin University of China, and hosted by the "
    "Eurasian Research Institute of RUC, titled \u201cSpace and Sanctions in Foreign-related Rule of "
    "Law\u201d was held on April 28th, both online via ZOOM and offline with the support of Renmin "
    "University of China Law School. The lecture was presented by Kurmanbek uulu Talanbek, Vice "
    "President of Kyrgyz National University\u2026")
EXC_IMI = ("国际货币网 > 出版物 > 研究报告 > 【IMI Report No.2516】2025人民币国际化课题成果发布稿；"
    "页面提供“预览/下载”入口，报告全文需通过预览或下载获取，HTML 正文不含稿件内容。")
EXC_MBA1 = ("【教授带你看企业】北控绿海能：布局全链条环保设施，守护“绿色北京”（发布时间：2024-03-29）"
    "3月20日，人大商学院MBA“教授带你看企业”系列活动在项目主任、财务与金融系况伟大教授带队下，"
    "赴环保企业——北京环境北控绿海能环保有限公司调研参访……2023年，公司被评为“国家高新技术企业”。")
EXC_MBA2 = ("【国际视野】2024GNAM联盟“洞悉与机遇：解码中国数字经济”国际交流周精彩回顾（发布时间：2024-03-25）"
    "2024年3月11-15日，作为2024全球高端管理联盟（GNAM）国际交流周主办方之一，中国人民大学商学院"
    "迎来联盟14所院校的35名MBA学生到访……")
EXC_MATH1 = ("教师个人主页：向田，教授，理学博士，博士生导师；主要研究方向：偏微分方程及其应用，"
    "非线性分析以及动力系统；办公室：北园1楼西配楼302；邮箱：&txiang@ruc.edu.cn；"
    "教育经历：2010.09-2014.05 杜兰大学（Tulane University）偏微分方程博士……")
EXC_MATH2 = ("教师个人主页：胡长英，副教授、管理学博士；主要研究方向：应用数学、运筹管理；"
    "办公室：信息楼327；工作经历：2002年7月-2018年6月中国人民大学信息学院，2018年7月至今"
    "中国人民大学数学学院；代表作《双层规划理论及其在管理中的应用》（国家知识产权出版社，2012）……")

def judge(url):
    """返回 (内容性质, 是否成功访问到内容, 备注, 截选)"""
    if "en.nads.ruc.edu.cn/ResearchUpdate" in url:
        return K_REAL, "是", "英文新闻全文（2023-06-15 发布）", EXC_EN_NADS
    if "se-office.ruc.edu.cn/images/" in url:
        return K_EMPTYSHELL, "否", ("URL 为爬取畸变路径（以 .com/s 结尾）；服务器返回微信 JS 壳页，"
                                    "可见文本仅 36 字符，无任何目标内容"), ""
    if url.startswith(("http://mail.", "https://mail.")):
        return K_LOGIN, "否（需登录）", "邮箱系统登录页", ""
    if "wksimpsearch" in url or "rdxzsimpsearch" in url:
        return K_LIST, "部分（列表，非目标正文）", "文库藏品/学者检索结果列表页", ""
    if "vstudy.ruc.edu.cn" in url:
        return K_JSSHELL, "否（无正文）", "Vue 单页应用外壳，仅返回“请开启 JavaScript”提示，正文由 JS 渲染", ""
    if "imi.ruc.edu.cn/cbw/yjbg" in url:
        return K_REPORT, "部分（正文在附件）", "IMI 研究报告落地页，标题/往期链接正常，全文需点“预览/下载”", EXC_IMI
    if "mba.rmbs.ruc.edu.cn" in url:
        if "g2oFpeyAhrnuO" in url:
            return K_REAL, "是", "MBA 新闻全文（教授带你看企业）", EXC_MBA1
        return K_REAL, "是", "MBA 新闻全文（GNAM 国际交流周回顾）", EXC_MBA2
    if "math.ruc.edu.cn/szdw/zgjs/" in url:
        if "txiang" in url:
            return K_REAL, "是", "数学学院教师个人主页（向田 教授）", EXC_MATH1
        return K_REAL, "是", "数学学院教师个人主页（胡长英 副教授）", EXC_MATH2
    return "其他", "待定", "", ""


def main():
    with open(JSON_IN, encoding="utf-8") as f:
        records = json.load(f)
    analysis = {}
    with open(ANALYSIS_IN, encoding="utf-8") as f:
        for a in json.load(f):
            analysis[a["url"]] = a

    for r in records:
        if r["category"] == "可访问-有内容":
            kind, ok, note, exc = judge(r["url"])
            r["content_kind"] = kind
            r["content_ok"] = ok
            if note:
                r["note"] = (r.get("note", "") + "；" + note).strip("；") if r.get("note") else note
            r["excerpt"] = exc
            a = analysis.get(r["url"])
            if a:
                r["visible_len"] = a["visible_len"]
                if not r.get("title") and a["title"]:
                    r["title"] = a["title"]
        elif r["category"] == "可访问-需登录认证":
            r["content_kind"] = K_LOGIN
            r["excerpt"] = ""
        elif r["category"] == "可访问-响应为空":
            r["content_kind"] = "空响应（200 但 0 字节）"
            r["excerpt"] = ""
        else:
            r["content_kind"] = "不可访问（%s）" % (r["error_type"] or r["status_code"])
            r["excerpt"] = ""

    # 统一分类口径
    for r in records:
        r["category"] = "可访问" if r["category"] != "不可访问" else "不可访问"

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=1)

    # ---------------- CSV ----------------
    cols = ["序号", "url", "host", "状态码", "错误类型", "是否成功访问到内容", "分类",
            "内容性质", "内容截选", "最终URL", "重定向次数", "content_type",
            "bytes_read", "title", "耗时秒", "备注", "原清单result", "原清单http",
            "原清单title"]
    with open(OUT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for i, r in enumerate(records, 1):
            w.writerow([i, r["url"], r["host"], r["status_code"], r["error_type"],
                        r["content_ok"], r["category"], r["content_kind"],
                        r["excerpt"][:300], r["final_url"], r["redirects"],
                        r["content_type"], r["bytes_read"], r["title"],
                        r["seconds"], r["note"], r["prior_result"],
                        r["prior_http"], r["prior_title"]])

    # ---------------- Markdown ----------------
    total = len(records)
    accessible = [r for r in records if r["category"] == "可访问"]
    inaccessible = [r for r in records if r["category"] == "不可访问"]
    kind_counter = Counter(r["content_kind"] for r in accessible)
    err_counter = Counter(r["error_type"] for r in inaccessible)
    real_pages = [r for r in accessible
                  if r["content_kind"] in (K_REAL, K_REPORT)]
    host_stat = OrderedDict()
    for r in records:
        h = r["host"] or "(未知)"
        d = host_stat.setdefault(h, {"总数": 0, "可访问": 0, "不可访问": 0, "真实内容": 0})
        d["总数"] += 1
        if r["category"] == "可访问":
            d["可访问"] += 1
            if r in real_pages:
                d["真实内容"] += 1
        else:
            d["不可访问"] += 1

    def prior_ok(r):
        return r["prior_result"] == "ok_html" or (
            r["prior_http"].isdigit() and 200 <= int(r["prior_http"]) < 400)
    recovered = [r for r in accessible if not prior_ok(r)]
    newly_broken = [r for r in inaccessible if prior_ok(r)]

    L = []
    A = L.append
    A("# 待验证 URL 清单（342 条）可访问性检查报告（修订版）")
    A("")
    A("- 检查时间：2026-10-22 20:43–21:10（GMT+8，实时逐一访问）")
    A("- 检查范围：清单中全部 %d 个链接（仅访问所列链接本身，自动跟随重定向）" % total)
    A("- 修订说明：初版报告将“HTTP 200 且响应体非空”计为“有内容”。经对全部 46 条二次内容甄别"
      "（登录表单/分页特征/URL 特征词命中/文件魔数/可见文本量/正文截选），**真正取到目标页面内容的仅 %d 条**，"
      "其余均为登录墙、检索列表页、JS 应用壳页、空壳/异常页或空响应。本版已按内容性质重新分类。" % len(real_pages))
    A("")
    A("## 一、总体结果")
    A("")
    A("| 结果 | 条数 | 占比 |")
    A("|---|---|---|")
    A("| 可访问（服务器返回 2xx/3xx） | %d | %.1f%% |" % (len(accessible), len(accessible) * 100.0 / total))
    A("| 不可访问（4xx/5xx 或网络层错误） | %d | %.1f%% |" % (len(inaccessible), len(inaccessible) * 100.0 / total))
    A("| **合计** | **%d** | 100%% |" % total)
    A("")
    A("**关键结论：342 条中可访问 %d 条，但其中真正取到目标内容的只有 %d 条"
      "（完整正文 %d 条 + 报告落地页 %d 条），约占全清单的 %.1f%%。**" % (
          len(accessible), len(real_pages),
          kind_counter.get(K_REAL, 0), kind_counter.get(K_REPORT, 0),
          len(real_pages) * 100.0 / total))
    A("")
    A("## 二、可访问链接的内容性质分布（二次甄别后）")
    A("")
    A("| 内容性质 | 条数 | 说明 |")
    A("|---|---|---|")
    kind_desc = [
        (K_REAL, "返回目标页面完整正文（新闻/教师主页等），已截选内容见第三节"),
        (K_REPORT, "报告详情落地页，标题与元数据正常，全文在“预览/下载”附件中"),
        (K_LOGIN, "被重定向至邮箱/CAS/微信 OAuth 登录页，未登录看不到正文（含 38 条统一身份认证跳转）"),
        (K_LIST, "wenku 文库检索结果列表页，有分页与结果条数，但非单件藏品正文"),
        (K_JSSHELL, "vstudy 云书房 Vue 单页应用外壳，仅 143 字符“请开启 JavaScript”提示"),
        (K_EMPTYSHELL, "se-office 的 21 条畸变 URL，返回微信 JS 壳页，可见文本仅 36 字符"),
        ("空响应（200 但 0 字节）", "HTTP 200 但响应体为空（0 字节或仅空白）"),
    ]
    for k, d in kind_desc:
        A("| %s | %d | %s |" % (k, kind_counter.get(k, 0), d))
    A("")
    A("## 三、真正取到内容的 %d 个页面（含内容截选）" % len(real_pages))
    A("")
    for i, r in enumerate(real_pages, 1):
        A("### %d. %s" % (i, r["url"]))
        A("")
        A("- 状态码：%s ｜ 最终 URL：%s ｜ 响应体：%s 字节 ｜ Content-Type：%s" % (
            r["status_code"], (r["final_url"] or "")[:120], r["bytes_read"],
            r["content_type"] or "-"))
        A("- 页面标题：%s" % (r["title"] or "（无）"))
        A("- 内容性质：%s ｜ 备注：%s" % (r["content_kind"], r.get("note", "")))
        A("- 内容截选：")
        A("")
        A("  > %s" % r["excerpt"])
        A("")
    A("## 四、其余可访问链接（%d 条）说明" % (len(accessible) - len(real_pages)))
    A("")
    A("- 登录/认证页 %d 条：mail.ruc.edu.cn、mail.rmbs.ruc.edu.cn（3 条）、mail.alu.ruc.edu.cn 为邮箱登录页；"
      "cmst.ruc.edu.cn（33 条）跳转人大 CAS 统一身份认证；v.ruc.edu.cn（4 条）跳转统一身份认证平台；"
      "zaizhiyan.rmbs.ruc.edu.cn（1 条）跳转微信 OAuth。" % kind_counter.get(K_LOGIN, 0))
    A("- 列表/搜索结果页 %d 条：wenku 文库“书信/书稿/公文/文章/笔记/综合/讲稿/随笔”分类检索及“学者专架”列表，"
      "分页与结果条数正常。" % kind_counter.get(K_LIST, 0))
    A("- JS 应用壳页 %d 条：vstudy.ruc.edu.cn 四个路径返回完全相同的 SPA 外壳（md5 相同），"
      "puzzle 监控页同理，均无正文。" % kind_counter.get(K_JSSHELL, 0))
    A("- 空壳/异常页 %d 条：se-office.ruc.edu.cn 的畸变 URL（原页链接被错误拼接，形如 "
      "`/images/2026-04/<uuid>.com/s`），服务器返回微信 JS 壳，无目标内容。" % kind_counter.get(K_EMPTYSHELL, 0))
    A("- 空响应 %d 条：HTTP 200 但 0 字节（集中在 rcb、io、iqh、kg.lsxy、lsxy、mg.lsxy、xyy 等站的 .blk.htm 页面，"
      "与原清单记录一致）。" % kind_counter.get("空响应（200 但 0 字节）", 0))
    A("")
    A("## 五、不可访问链接清单（%d 条）" % len(inaccessible))
    A("")
    A("| 错误类型 | 条数 |")
    A("|---|---|")
    for e, n in err_counter.most_common():
        A("| %s | %d |" % (e, n))
    A("")
    A("| # | URL | 状态码/错误类型 |")
    A("|---|---|---|")
    n = 0
    for r in records:
        if r["category"] == "不可访问":
            n += 1
            A("| %d | %s | %s |" % (n, r["url"], r["status_code"] or r["error_type"]))
    A("")
    A("## 六、按主机（站点）汇总")
    A("")
    A("| 主机 | 链接数 | 可访问 | 其中真实内容 | 不可访问 |")
    A("|---|---|---|---|---|")
    for h, d in sorted(host_stat.items(), key=lambda kv: (-kv[1]["总数"], kv[0])):
        A("| %s | %d | %d | %d | %d |" % (h, d["总数"], d["可访问"], d["真实内容"], d["不可访问"]))
    A("")
    A("## 七、与清单原有检查结果对比")
    A("")
    A("- 原清单记录为失败/异常、本次复检**恢复可访问**：%d 条（vstudy.ruc.edu.cn 5 条由 403 变 200；"
      "info.ruc.edu.cn 1 条由 502 变 200）" % len(recovered))
    A("- 原清单记录为正常、本次复检**新增不可访问**：%d 条（均为 wenku 在线 PDF，跳转 fulltext.ruc.edu.cn 后连接被中止，"
      "该平台仅校园网可访问）" % len(newly_broken))
    A("")
    A("## 八、本次检查的网络配置情况")
    A("")
    A("| 项目 | 配置 |")
    A("|---|---|")
    A("| 检查时间 | 2026-10-22 20:43–21:10（GMT+8） |")
    A("| 执行环境 | 本机 Windows（Git Bash Shell），Python 3.13.14，仅用标准库 urllib（无第三方依赖）；curl 用于关键样本交叉复核 |")
    A("| 网络位置 | 当前为**校园网之外**的网络（依据：fulltext.ruc.edu.cn 连接被拒、CAS/微信登录墙、多站 502/404 表现） |")
    A("| 代理 | 未使用任何代理，请求由本机直接发出 |")
    A("| User-Agent | Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 |")
    A("| 请求头 | Accept: text/html,application/xhtml+xml,*/*;q=0.8；Accept-Language: zh-CN,zh;q=0.9；Connection: close |")
    A("| 请求方法 | GET（未发送 Accept-Encoding，响应为未压缩原文） |")
    A("| 超时 | 单请求 12 秒；网络类失败（超时/连接重置/拒止）自动重试 1 次（20 秒） |")
    A("| 并发 | 10 个线程 |")
    A("| 重定向 | 自动跟随（上限 10 跳），记录最终 URL 与跳转数 |")
    A("| TLS | 关闭证书校验（个别站点证书链不完整） |")
    A("| 执行沙箱 | 本会话沙箱会拦截后台进程出网（返回 0 字节的假 403，曾导致首轮结果失真，已作废）；正式检查均在关闭沙箱隔离的前台任务中完成 |")
    A("| 结果校验 | 关键样本用 curl 交叉复核并复现（icit.ruc.edu.cn 404、io.ruc.edu.cn 200、ims.ruc.edu.cn 502、fulltext.ruc.edu.cn 连接中止、wenku 在线 PDF×3） |")
    A("")
    A("## 九、检查方法与判定标准")
    A("")
    A("1. 对每个链接发起真实 HTTP(S) GET 请求，记录状态码、最终 URL、重定向次数、Content-Type、响应体字节数、页面标题与耗时；")
    A("2. 第一轮判定：可访问 = 2xx/3xx 且有响应；不可访问 = 4xx/5xx 或网络层错误（超时、DNS 失败、连接中止等）；")
    A("3. 第二轮内容甄别（针对 46 条“200 且有响应体”的链接）：识别登录表单（password 输入框/CAS/微信 OAuth）、"
      "列表页特征（标题“列表页面”、simpsearch、分页参数）、JS 应用壳（“请开启 JavaScript”提示、多路径响应 md5 相同）、"
      "URL 特征词是否在正文中出现、可见文本量、二进制文件魔数，并人工复核全部 46 条的正文截选；")
    A("4. 判定口径：**“取到内容” = 返回目标页面正文或详情落地页**；登录墙、列表页、壳页、空响应均不计入。")
    A("")
    A("逐条明细见同目录《URL检查结果_342条_20261022.csv》（含内容性质、内容截选、原清单记录对比）。")
    A("")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(L))

    print("已更新：")
    print(" ", OUT_CSV)
    print(" ", OUT_JSON)
    print(" ", OUT_MD)
    print()
    print("可访问 %d / 不可访问 %d" % (len(accessible), len(inaccessible)))
    print("内容性质分布：")
    for k, n in kind_counter.most_common():
        print("  %s: %d" % (k, n))
    print("真实内容页面 %d 条：" % len(real_pages))
    for r in real_pages:
        print("  -", r["url"][:90])


if __name__ == "__main__":
    main()
