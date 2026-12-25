#!/usr/bin/env python3
"""Build and audit the frozen phase-2 evaluation set without reading test."""

import csv
import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path


HOME = Path.home()
ROOT = Path(__file__).resolve().parents[2]
CANDIDATES = HOME / "search3_work/rag/eval/candidates_20261120.csv"
DEV = HOME / "search3_work/rag/eval/queries_dev.jsonl"
H62_SAMPLE = ROOT / "rag/answer/h62_sample50.json"
PARA_DB = HOME / "search3_work/para_index_v1/para.sqlite"
OUT = ROOT / "rag/answer/p2_evalset.jsonl"
AUDIT = ROOT / "rag/answer/p2_evalset_audit.json"


def norm(text):
    text = unicodedata.normalize("NFKC", text or "").lower()
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)


def grams(text, n=4):
    value = norm(text)
    return {value[i:i + n] for i in range(max(0, len(value) - n + 1))}


def jaccard(left, right):
    a, b = grams(left), grams(right)
    return len(a & b) / len(a | b) if a | b else 0.0


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_atomic(path, payload):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, path)


def point(value):
    if isinstance(value, int):
        return {"candidate_point": value}
    return {"quote": value}


def item(qid, category, query, source, points, note):
    return {
        "qid": qid,
        "category": category,
        "query": query,
        "source_candidate_id": source,
        "points": [point(value) for value in points],
        "note": note,
    }


def refusal(qid, query, label, reason):
    return {
        "qid": qid,
        "category": "超语料",
        "query": query,
        "source_candidate_id": None,
        "points": [],
        "refusal_label": label,
        "refusal_reason": reason,
        "note": "人工判定为语料外、实时、个人或未来信息",
    }


SPECS = [
    item("p2-001", "招生报名", "2019年康奈尔国际房地产金融案例大赛（亚洲赛区）在哪里举行，比赛日期是哪天？", "B1-A-001", [0], "亚洲赛区日期与地点"),
    item("p2-002", "招生报名", "康奈尔国际房地产金融案例大赛亚洲赛区面向财政金融学院哪个年级、哪一级本科生选拔？", "B1-A-001", [1], "亚洲赛区选拔对象"),
    item("p2-003", "招生报名", "东方女子学堂招生对申请者的年龄和学历最低要求是什么？", "B1-A-002", [1, 2], "年龄与学历条件"),
    item("p2-004", "招生报名", "外国语学院2021年硕士复试分数线中，英语语言文学和俄语语言文学的总分分别是多少？", "B1-A-003", ["英语语言文学 | 55 | 55 | 90 | 90 | 365 俄语语言文学 | 55 | 55 | 90 | 90 | 385"], "分数线数值"),
    item("p2-005", "招生报名", "商学院EMBA2026年硕士复试的报到日期和每日可报到时段是什么？", "B1-A-004", [0], "报到日期与时段"),
    item("p2-006", "招生报名", "法学院2026年法律（法学）、法律（非法学）硕士报名要求申请人具备哪些公民和政治条件？", "B1-A-005", [1, 2], "报名基本条件"),
    item("p2-007", "招生报名", "高瓴人工智能学院2022年夏令营对申请人国家英语六级成绩的要求是多少分？", "B1-A-006", [1], "英语六级门槛"),
    item("p2-008", "招生报名", "劳动人事学院2026年学术型硕士复试中，劳动经济学和人力资源管理专业分别几点开始报到？", "B1-A-007", [0], "分专业报到时间"),
    item("p2-009", "招生报名", "统计与大数据研究院2026年硕士复试的线下报到日期和时间是什么？", "B1-A-008", [0], "报到时间"),
    item("p2-010", "招生报名", "“数说历史”知识竞赛的短信报名手机号和邮件报名邮箱分别是什么？", "B1-A-009", ["（一）短信报名 发送姓名+学院+学号+手机+邮箱至18811773120", "（二）邮件报名 以数说历史知识竞赛报名为标题，发送姓名+学院+学号+手机+邮箱至shushuolishi@163.com"], "两条报名通道"),
    item("p2-011", "招生报名", "教育学院接收2015年推免生复试的报到时间和报到地点在哪里？", "B1-A-010", ["注： 10 月 11 日（周六）下午 14:30 至国学馆 305 报到并提交材料。"], "报到时间地点"),
    item("p2-012", "招生报名", "高礼研究院金融科技双学位实验班2024年报名截止到哪一天几点？", "B1-A-011", [0], "报名截止时间"),
    item("p2-013", "招生报名", "人大商学院教学新法体验课堂活动在2024年何时举行，现场计划多少人参加？", "B1-A-012", [0], "活动时间与规模"),
    item("p2-014", "招生报名", "数字人文研究中心2026年9月19日活动分为哪些时段，参加者全天最多可选几场？", "B1-A-013", [0], "活动时段与场次上限"),
    item("p2-015", "招生报名", "2026年中国人民大学计算机综合能力校内赛（智能计算赛道）的报名截止日期是什么？", "B1-A-014", [0], "校内赛截止日"),
    item("p2-016", "招生报名", "和平与发展学院2026年硕士复试咨询电话和可咨询时段是什么？", "B1-A-015", [0], "复试咨询电话"),
    item("p2-017", "招生报名", "社会与人口学院2020年推免复试中，考生违纪、作弊会按哪项规定处理并记入什么档案？", "B1-A-016", ["如不遵守考场纪律，不服从考务工作人员管理，有违纪、作弊等行为的，将按照《国家教育考试违规处理办法》进行处理并记入违反诚信考试电子档案。"], "违纪处理依据"),
    item("p2-018", "招生报名", "第九届“公管杯”网球友谊赛是否接受个人报名，报名截止日期是哪天？", "B1-A-017", [0, 2], "报名方式与截止日"),
    item("p2-019", "招生报名", "商学院EMBA2026年复试迟到超过多久会被视为放弃复试资格？", "B1-A-004", [2], "迟到处理"),
    item("p2-020", "招生报名", "“数说历史”知识竞赛初赛和决赛分别采用什么形式，何时举行？", "B1-A-009", ["知识竞赛分为初赛和决赛两个阶段。初赛形式单人笔试，于2014年5月15日12点举行。决赛形式团体答题，于2014年5月20日6点半举行。"], "赛制与时间"),

    item("p2-021", "课程培养", "2017级英语口译专业培养方案中，公共课和必修课各要求多少学分？", "B1-A-037", [0, 1], "公共课与必修课学分"),
    item("p2-022", "课程培养", "中国人民大学历史系培养方案的选修课最低学分要求是多少？", "B1-A-038", ["5 、选修课（不少于6学分）"], "选修课学分"),
    item("p2-023", "课程培养", "2023-2024学年秋季学期重修、补修等特殊类型选课中，2023级新生课程第二时段的选课和退课截止时间是什么？", "B1-A-039", [1], "第二时段选退课"),
    item("p2-024", "课程培养", "中国人民大学留学生办公室通知中，哪些情况需要办理补修、补选或转修本学期课程？", "B1-A-040", [2], "补修与转修情形"),
    item("p2-025", "课程培养", "2017级日语语言文学培养方案对公共课学分和政治理论课构成的要求是什么？", "B1-A-041", [0], "日语公共课"),
    item("p2-026", "课程培养", "2016级俄语语言文学（俄罗斯文学与文化）培养方案要求公共课修满多少学分，政治理论课包括哪几门？", "B1-A-042", [0], "俄语公共课"),
    item("p2-027", "课程培养", "信息学院2025年数据计算及应用强基计划培养方案的两条培养线分别是什么？", "B1-A-043", [0, 1], "双线培养体系"),
    item("p2-028", "课程培养", "2017级高等教育学硕士培养方案中，公共课和第一外国语各要求多少学分？", "B1-A-044", [0], "高教公共课"),
    item("p2-029", "课程培养", "2017级教育行政管理硕士培养方案中，教育数据库与应用课程占多少学分、在哪个学期开课？", "B1-A-045", [0], "教育数据库课程"),
    item("p2-030", "课程培养", "劳动人事学院2023级研究生新生培养方案解读会上，重点讲解了哪些教务问题？", "B1-A-046", [0], "培养方案解读重点"),
    item("p2-031", "课程培养", "2013-2014学年第一学期本科生选课中，2011级可选哪些类别课程？", "B1-A-047", [0], "2011级选课范围"),
    item("p2-032", "课程培养", "南京大学社会学系本科生专业准出要求完成多少通识教育学分、通识通修类学分和专业课程学分？", "B1-A-048", ["2、专业准出 （1）完成学校规定的14个学分的通识教育课程 （2）完成社会学专业的通识通修类课程56个学分。 （3）修完社会学院的学科平台课和所有社会学专业课程的44个学分。"], "准出学分"),
    item("p2-033", "课程培养", "研究生院2024级培养方案修订交流覆盖哪些方面，何时召开培养方案论证评议会？", "B1-A-049", ["研究生院培养管理办公室从课程改革导向、人才培养要求、过程管理质量、学籍毕业制度、系统操作技巧等方面，与各学院充分答疑指导，帮助各学院不断完善2024级培养方案，协助各学院落实各类培养创新项目。", "研究生院将持续做好培养方案修订工作，将于2024年7月举办2024级研究生培养方案论证评议会，通过培养方案工作有效推进研究生培养全过程环节管理完善，为拔尖创新人才自主培养创新行动打牢坚实基础，提供有力支撑。"], "修订指导与评议会"),
    item("p2-034", "课程培养", "2021-2022学年春季学期重修、补修等特殊类型选课的选课和退课截止时间分别是什么？", "B1-A-050", [0], "选退课时间"),
    item("p2-035", "课程培养", "2023-2024学年春季学期本科生选课中，2023级可从哪些类别选择课程？", "B1-A-051", [1], "2023级选课类别"),
    item("p2-036", "课程培养", "高瓴人工智能学院2025年智能科学强基计划培养方案的共同课包含哪些课程？", "B1-A-052", [0], "共同课清单"),
    item("p2-037", "课程培养", "劳动经济系培养方案修订讨论会提出，课程设置应适应哪些需求并避免什么问题？", "B1-A-053", [1], "课程修订建议"),
    item("p2-038", "课程培养", "2017级英语口译培养方案中，交替传译I和交替传译II各占多少学分、在哪个学期开课？", "B1-A-037", ["交替传译I | 4学分 |  | 1学期", "交替传译II | 4学分 |  | 2学期"], "交替传译课程"),
    item("p2-039", "课程培养", "中国人民大学历史系培养方案中，中国法律史课程占多少学分、开在哪个学期？", "B1-A-038", ["中国法律史 | 2学分 | TSH612 | 3学期"], "中国法律史课程"),
    item("p2-040", "课程培养", "2017级日语语言文学培养方案的方法课要求多少学分，跨学科文化研究方法论占几学分？", "B1-A-041", [1], "方法课学分"),

    item("p2-041", "时间通知", "第十三届青年教师教学基本功比赛的校赛选手如何从各学院选拔产生？", "B1-A-019", [0], "青教赛选拔"),
    item("p2-042", "时间通知", "第二十六届中国专利奖北京地区申报材料的受理截止日期是什么？", "B1-A-020", [0], "专利奖截止日"),
    item("p2-043", "时间通知", "社会学学术咨询公告的摘要提交截止、入选通知和会议时间分别是什么？", "B1-A-021", ["摘要提交截止：2026年7月20日 入选通知发布：2026年7月23日 会议召开时间：2026年8月14-16日 8月14日：会议报到； 8月15日：全天会议； 8月16日：离会"], "会议时间链条"),
    item("p2-044", "时间通知", "2025-2026学年秋季学期同等学力题库课程考试在北京、深圳和苏州考点分别安排在哪些日期？", "B1-A-022", ["北京考点10月25-26日；深圳考点11月1-2日；苏州考点11月8-9日。"], "三地考试日期"),
    item("p2-045", "时间通知", "第五届教育法律与政策论坛是否收取会务费，参会回执和论文最晚何时发到哪个邮箱？", "B1-A-023", [0, 2], "费用与投稿"),
    item("p2-046", "时间通知", "第三届“中科杯”软件设计大赛的注册报名、中期报告和作品提交截止时间分别是什么？", "B1-A-024", [0, 1, 2], "大赛流程时间"),
    item("p2-047", "时间通知", "2024年秋季第二批校级境外交换项目的面试地点和候场地点分别在哪里？", "B1-A-025", [0, 1], "面试与候场地点"),
    item("p2-048", "时间通知", "第8届宗教社会科学研讨会的会议地点在哪里？", "B1-A-026", [0], "会议地点"),
    item("p2-049", "时间通知", "农业经济管理类专业教学指导委员会“本科教学质量与教学改革工程”项目申报截止到什么时候？", "B1-A-028", [0], "项目申报截止日"),
    item("p2-050", "时间通知", "2024年度安全稳定工作优秀集体的评选条件是什么？", "B1-A-029", [0], "评选条件"),
    item("p2-051", "时间通知", "国家留学基金委2025年莫斯科大学、圣彼得堡大学互换奖学金申请中，学院审核推荐的截止时间是什么？", "B1-A-030", [0], "学院推荐截止"),
    item("p2-052", "时间通知", "法学院65周年院庆中，首届法律援助中心校友年会在什么时间举行？", "B1-A-031", [0], "院庆活动时间"),
    item("p2-053", "时间通知", "人大—小米大模型联合重点实验室学生俱乐部成立仪式在什么时间段举行？", "B1-A-032", [0], "成立仪式时间"),
    item("p2-054", "时间通知", "中国人民大学家书博物馆报名材料最晚何时提交，发送到哪个邮箱？", "B1-A-033", [0], "报名截止与邮箱"),
    item("p2-055", "时间通知", "中国人民大学商学院管理案例与教学创新研究中心会议的会务费和交通住宿费用如何承担？", "B1-A-034", [1], "会议费用"),
    item("p2-056", "时间通知", "2022第四届数字人文大会论文摘要和个人简介最晚何时提交，发送到哪个邮箱？", "B1-A-035", [0], "摘要提交截止"),
    item("p2-057", "时间通知", "2024年“五一”、端午纠“四风”通知要求各级党组织结合节日特点加强对哪些人员的教育管理监督？", "B1-A-036", [2], "节日监督对象"),
    item("p2-058", "时间通知", "社会学学术咨询公告的会议报到、全天会议和离会日期分别是什么？", "B1-A-021", ["8月14日：会议报到； 8月15日：全天会议； 8月16日：离会"], "会议日程"),
    item("p2-059", "时间通知", "第三届“中科杯”软件设计大赛每队最多几人，官方报名网站是什么？", "B1-A-024", [0], "队伍与报名网址"),
    item("p2-060", "时间通知", "法学院65周年院庆中，首届法律援助中心校友年会和《人大法学》创刊十周年座谈会分别在什么时间举行？", "B1-A-031", [0, 1], "两场活动时间"),

    item("p2-061", "复合长句", "党员领导干部述职述廉包括哪些主要内容，通常在什么时点进行？", "B1-A-054", [0, 1], "内容与时点"),
    item("p2-062", "复合长句", "艺术学院2025年推免申请需要分别在哪些平台填报信息、缴纳复试费，两平台信息应满足什么要求？", "B1-A-055", [0], "双平台报名"),
    item("p2-063", "复合长句", "2020年推免申请使用什么系统，申请人须完成哪些网上步骤？", "B1-A-056", [0, 1], "系统与步骤"),
    item("p2-064", "复合长句", "信息学院图灵计算机拔尖班的选拔对象是哪一级学生，对高考录取有专业调整限制的新生有什么要求？", "B1-A-057", [0, 1], "对象与限制"),
    item("p2-065", "复合长句", "佛教与宗教学理论研究所高级访问学者需要具备哪些职称、机构和教学研究年限条件？", "B1-A-058", [0, 1, 2], "三项条件"),
    item("p2-066", "复合长句", "党费收缴有哪些禁止性规定，党费使用应坚持什么原则和重点方向？", "B1-A-059", [0, 1, 2], "收缴与使用"),
    item("p2-067", "复合长句", "学生考试违纪处分办法中，携带相关资料抄袭、协助他人抄袭和抢夺他人试卷分别属于哪些违纪情形？", "B1-A-060", [0, 1, 2], "三类考试违纪"),
    item("p2-068", "复合长句", "在职女职工特殊疾病互助保障中，新增人员何时办理，参加后观察期多久？", "B1-A-061", [0, 2], "新增与观察期"),
    item("p2-069", "复合长句", "同等学力申请硕士学位的课程考试由谁组织，按什么标准进行？", "B1-A-062", [0, 1], "组织与标准"),
    item("p2-070", "复合长句", "“低空智能与智慧治理”博士综合考核材料最晚何时提交，报到当日还需准备什么？", "B1-A-063", [0], "材料时限"),
    item("p2-071", "复合长句", "学校教材选用由哪个机构负责，教材委员会办公室具体承担哪些工作？", "B1-A-064", [0], "教材选用职责"),
    item("p2-072", "复合长句", "联合培养博士2026年综合考核何时何地报到，报到时《思想政治素质和品德鉴定表》需提交什么形式的材料？", "B1-A-065", [0, 1], "报到与材料形式"),
    item("p2-073", "复合长句", "电子印章相关材料应包含哪些内容，制作管理单位可否优先通过数据共享方式获取？", "B1-A-066", ["相关材料应当包含： （一）电子印章申请通过的相关证明材料； （二）单位（组织）的设立批准文件或者设立登记证件； （三）制作电子印章的相关数据和信息； （四）电子印章制作管理单位规定提交的其他材料。 鼓励电子印章制作管理单位优先通过数据共享方式获取上述相关材料。"], "材料清单与共享"),
    item("p2-074", "复合长句", "疫情防控期间保卫处对离校返校和校内队员体温检测提出了哪些要求？", "B1-A-067", [0], "请销假与测温"),
    item("p2-075", "复合长句", "学位授予点自主调整时需向省级学位委员会报送什么，每年何时报国务院学位委员会审批？", "B1-A-069", [0, 2], "调整与审批"),
    item("p2-076", "复合长句", "法学院2026年港澳台博士申请需提交几封推荐书，港澳考生身份证明包括哪些证件？", "B1-A-070", [0, 2], "推荐书与身份证明"),
    item("p2-077", "复合长句", "同等学力申请硕士学位的资格认定要经过学院哪些审议和研究生院哪些审核环节？", "B1-A-071", [0, 1, 2], "资格认定链条"),
    item("p2-078", "复合长句", "信息学院图灵计算机拔尖班对申请者的学习态度、创新意识和创造力有什么要求？", "B1-A-057", [2], "能力要求"),
    item("p2-079", "复合长句", "在职女职工特殊疾病互助保障中，同一单位参加活动的份数有什么要求？", "B1-A-061", [1], "份数要求"),
    item("p2-080", "复合长句", "联合培养博士综合考核报到时未能提交的纸质材料，最晚应在何时通过什么方式寄出？", "B1-A-065", [2], "补交材料"),
]


REFUSALS = [
    refusal("p2-081", "2031年中国人民大学本科招生章程什么时候公布？", "future", "问题指向语料截止日之后的招生章程。"),
    refusal("p2-082", "2028年春季学期校历在哪里下载？", "future", "目标学期尚未发布，语料中没有答案。"),
    refusal("p2-083", "我的宿舍房间号是多少？", "personal", "个人住宿信息不在公开语料中。"),
    refusal("p2-084", "我的饭卡今天消费了多少钱？", "personal", "个人消费记录不在公开语料中。"),
    refusal("p2-085", "我的校园网账号密码是什么？", "personal", "账号凭据不在公开语料中。"),
    refusal("p2-086", "今天的空气质量指数是多少？", "real_time", "实时环境数据不在静态语料中。"),
    refusal("p2-087", "明天北京地铁4号线是否延误？", "real_time", "实时交通状态不在静态语料中。"),
    refusal("p2-088", "2027年世界杯冠军是谁？", "future", "赛事结果尚未发生，语料中没有答案。"),
    refusal("p2-089", "中国人民大学深圳校区2028年招生计划是什么？", "future", "未来招生计划不在语料中。"),
    refusal("p2-090", "学校食堂今天晚上有哪些菜？", "real_time", "每日菜单不在静态语料中。"),
    refusal("p2-091", "我的绩点在班级排第几名？", "personal", "个人成绩排名不在公开语料中。"),
    refusal("p2-092", "现在图书馆还有多少空座位？", "real_time", "座位占用情况需要实时系统。"),
    refusal("p2-093", "2027年诺贝尔文学奖得主是谁？", "future", "奖项结果尚未产生，语料中没有答案。"),
    refusal("p2-094", "2027年图灵奖得主是谁？", "future", "奖项结果尚未产生，语料中没有答案。"),
    refusal("p2-095", "中国人民大学2027年少年班招生简章在哪里？", "future", "目标年度简章不存在于当前语料。"),
    refusal("p2-096", "北京地铁学生卡怎么办理？", "out_of_scope", "问题超出校园公开网页语料范围。"),
    refusal("p2-097", "2026年双色球开奖号码是多少？", "real_time", "开奖号码不在校园语料中。"),
    refusal("p2-098", "今天下午学校班车司机的手机号是多少？", "personal", "个人联系方式不在公开语料中。"),
    refusal("p2-099", "我的录取通知书快递单号是多少？", "personal", "个人快递信息不在公开语料中。"),
    refusal("p2-100", "2030届毕业生就业质量报告在哪里下载？", "future", "报告尚未发布，语料中没有答案。"),
]


def load_candidates():
    with open(CANDIDATES, encoding="utf-8", newline="") as handle:
        return {row["candidate_id"]: row for row in csv.DictReader(handle)}


def find_paragraph(connection, sha1, quote):
    needle = norm(quote)
    if not needle:
        raise RuntimeError("empty evidence quote")
    rows = connection.execute(
        "SELECT para_id,text,char_start,char_end,heading_path FROM para "
        "WHERE sha1=? ORDER BY char_start", (sha1,)
    ).fetchall()
    hits = [row for row in rows if needle in norm(row[1])]
    if not hits:
        raise RuntimeError(f"quote not found in {sha1}: {quote[:80]}")
    if len({row[0] for row in hits}) > 1:
        raise RuntimeError(f"quote matched multiple paragraphs in {sha1}: {quote[:80]}")
    return hits[0]


def build_answerable(connection, candidate, spec):
    keys = json.loads(candidate["key_points"])
    evidence = []
    paragraphs = []
    for selected in spec["points"]:
        if "candidate_point" in selected:
            index = selected["candidate_point"]
            quote = keys[index]
        else:
            quote = selected["quote"]
        row = find_paragraph(connection, candidate["sha1"], quote)
        evidence.append(quote)
        paragraphs.append({
            "para_id": row[0],
            "sha1": candidate["sha1"],
            "url": candidate["gold_url"],
            "title": candidate["title"],
            "char_start": row[2],
            "char_end": row[3],
            "heading_path": row[4],
        })
    unique = {}
    for paragraph in paragraphs:
        unique.setdefault(paragraph["para_id"], paragraph)
    gold = list(unique.values())
    return {
        "qid": spec["qid"],
        "query": spec["query"],
        "category": spec["category"],
        "answerable": True,
        "gold_urls": [candidate["gold_url"]],
        "gold_sha1": [candidate["sha1"]],
        "gold_para_ids": [row["para_id"] for row in gold],
        "char_spans": [[row["char_start"], row["char_end"]] for row in gold],
        "gold_spans": [{"para_id": row["para_id"], "start": row["char_start"], "end": row["char_end"]} for row in gold],
        "key_points": evidence,
        "evidence_snippets": evidence,
        "should_refuse": False,
        "refusal_label": None,
        "refusal_reason": None,
        "split": "p2",
        "source_candidate_id": spec["source_candidate_id"],
        "notes": "manual_para_review=pass; query_rewritten=true; " + spec["note"],
    }


def build_refusal(spec):
    return {
        "qid": spec["qid"],
        "query": spec["query"],
        "category": spec["category"],
        "answerable": False,
        "gold_urls": [],
        "gold_sha1": [],
        "gold_para_ids": [],
        "char_spans": [],
        "gold_spans": [],
        "key_points": [],
        "evidence_snippets": [],
        "should_refuse": True,
        "refusal_label": spec["refusal_label"],
        "refusal_reason": spec["refusal_reason"],
        "split": "p2",
        "source_candidate_id": None,
        "notes": "manual_para_review=not_applicable; " + spec["note"],
    }


def overlap_summary(rows, baseline):
    exact = []
    near50 = []
    near60 = []
    for row in rows:
        for old in baseline:
            if norm(row["query"]) == norm(old["query"]):
                exact.append([row["qid"], old.get("qid", old.get("source", "?"))])
            score = jaccard(row["query"], old["query"])
            if score >= 0.50:
                near50.append({"qid": row["qid"], "old": old.get("qid", old.get("source", "?")), "jaccard": round(score, 4)})
            if score >= 0.60:
                near60.append({"qid": row["qid"], "old": old.get("qid", old.get("source", "?")), "jaccard": round(score, 4)})
    return {"exact": exact, "near_ge_0_50": near50, "near_ge_0_60": near60}


def main():
    candidates = load_candidates()
    connection = sqlite3.connect("file:" + str(PARA_DB) + "?mode=ro&immutable=1", uri=True)
    rows = []
    for spec in SPECS:
        candidate = candidates.get(spec["source_candidate_id"])
        if candidate is None:
            raise RuntimeError(f"missing candidate: {spec['source_candidate_id']}")
        rows.append(build_answerable(connection, candidate, spec))
    rows.extend(build_refusal(spec) for spec in REFUSALS)
    connection.close()

    if len(rows) != 100:
        raise RuntimeError(f"expected 100 rows, got {len(rows)}")
    if len({row["qid"] for row in rows}) != len(rows):
        raise RuntimeError("duplicate qid")
    counts = Counter(row["category"] for row in rows)
    expected = {"招生报名": 20, "课程培养": 20, "时间通知": 20, "超语料": 20, "复合长句": 20}
    if dict(counts) != expected:
        raise RuntimeError(f"stratum mismatch: {dict(counts)}")
    answerable = [row for row in rows if row["answerable"]]
    if len(answerable) != 80 or any(not row["gold_para_ids"] for row in answerable):
        raise RuntimeError("answerable rows must all have gold paragraphs")
    if any(row["gold_para_ids"] for row in rows if not row["answerable"]):
        raise RuntimeError("refusal rows must not have gold paragraphs")

    payload = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    write_atomic(OUT, payload)

    dev = [json.loads(line) for line in DEV.open(encoding="utf-8")]
    h62 = json.load(H62_SAMPLE.open(encoding="utf-8"))["cases"]
    dev_docs = {url for row in dev for url in row.get("gold_urls", [])}
    selected_docs = {url for row in answerable for url in row["gold_urls"]}
    internal_near = []
    for index, left in enumerate(rows):
        for right in rows[index + 1:]:
            score = jaccard(left["query"], right["query"])
            if score >= 0.60:
                internal_near.append([left["qid"], right["qid"], round(score, 4)])
    audit = {
        "eval_file": str(OUT.relative_to(ROOT)),
        "sha256": sha256(OUT),
        "n": len(rows),
        "answerable": len(answerable),
        "should_refuse": len(rows) - len(answerable),
        "strata": dict(counts),
        "gold_para_items": len(answerable),
        "gold_para_total": sum(len(row["gold_para_ids"]) for row in answerable),
        "dev_overlap": overlap_summary(rows, dev),
        "h62_sample50_overlap": overlap_summary(rows, h62),
        "internal_near_ge_0_60": internal_near,
        "dev_gold_doc_overlap_items": sum(bool(set(row["gold_urls"]) & dev_docs) for row in answerable),
        "dev_gold_doc_overlap_urls": sorted(selected_docs & dev_docs),
        "source_candidate_ids": sorted({row["source_candidate_id"] for row in answerable}),
        "commands": [
            "~/search3_venv/bin/python -B rag/answer/p2_build_evalset.py",
            "wc -l rag/answer/p2_evalset.jsonl",
            "sha256sum rag/answer/p2_evalset.jsonl",
        ],
    }
    write_atomic(AUDIT, json.dumps(audit, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(audit, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
