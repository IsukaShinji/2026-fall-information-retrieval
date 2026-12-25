# W4 相关性标注复核

- 总行数：350；rel 分布：0=136, 1=94, 2=31, 3=49, 4=40；0 分占比 38.86%
- L1=316（exact 286 / norm 30），L2=8，L3=26；inaccessible 判 0=26
- 空分判 0：0；三票缺失≥2 交人工：0
- 各 query 分布：
  - 中国人民大学本科生体质健康测试安排及毕业要求：0=22, 1=13, 2=8, 3=3, 4=0
  - 中国人民大学 生源地助学贷款 回执码 录入时间 未录入：0=43, 1=39, 2=2, 3=0, 4=0
  - site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间：0=20, 1=20, 2=11, 3=41, 4=37
  - 人大 室外体育场地 借用申请 办理部门：0=29, 1=4, 2=7, 3=4, 4=3
  - 人工智能生成图片 著作权 独创性 作者署名权 信息网络传播权 北京互联网法院：0=22, 1=18, 2=3, 3=1, 4=0
- 各模型 error 计数：无
- |三票极差|≥2 高分歧：20 条
  - row_no=54 s1=0 s2=2 s3=1 final=1 query=中国人民大学 生源地助学贷款 回执码 录入时间 未录入 url=https://irm.ruc.edu.cn/xydt/tzgg/b6ba83da97f344d5b84b925c7a39c472.htm
    理由：r1=文档主题为毕业确认申请，未涉及回执码录入相关内容 | r2=涉及生源地助学贷款及学生系统操作，但未提及回执码录入时间或未 | r3=同属生源地助学贷款，但仅讲毕业确认，未涉及回执码录入
  - row_no=88 s1=0 s2=2 s3=1 final=1 query=中国人民大学 生源地助学贷款 回执码 录入时间 未录入 url=https://phi.ruc.edu.cn/xwtz/tzgg/1cca6f1321034241af1795756de06ed6.htm
    理由：r1=文档主题为学费缓交申请，虽提及生源地贷款但未涉及回执码录入信 | r2=提及生源地助学贷款及学费缓交，但未涉及回执码录入时间或未录入 | r3=仅说明生源地助学贷款缓交手续，未涉及回执码录入
  - row_no=115 s1=0 s2=1 s3=2 final=1 query=中国人民大学 生源地助学贷款 回执码 录入时间 未录入 url=https://rmbs.ruc.edu.cn/xwzx/tzgg/29737713d83e4ef9b5f5b56ff7c17ef7.htm
    理由：r1=文档主题为校园地贷款申请，仅末尾提及生源地贷款需交证明，未涉 | r2=提及生源地贷款受理证明提交，但未涉及回执码录入时间或未录入处 | r3=说明受理证明提交地点，但未说明回执码录入时间及未录入处理
  - row_no=149 s1=0 s2=2 s3=1 final=1 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=http://sids.ruc.edu.cn/zpxx/tzgg/b2ebddef6f734726be62ca711333bf92.htm
    理由：r1=文档主题是交叉创新研究计划（X创），非大创/创新杯申报通知 | r2=涉及小创相关项目申报并给出截止时间，但并非大创或创新杯申报通 | r3=正文为X创申报通知，仅提及大创和小创
  - row_no=153 s1=3 s2=2 s3=4 final=3 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=http://youth.ruc.edu.cn/pphd/shsj/tzgg/5e2389b23bd44cf2996a4b598c4129dd.htm
    理由：r1=创新杯申报通知，含截止时间、流程要求，但为学院级通知 | r2=包含创新杯小创申报要求及截止时间，但属学院通知，未覆盖大创 | r3=创新杯院级申报公告明确截止日期及提交要求
  - row_no=169 s1=4 s2=3 s3=2 final=3 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=http://youth.ruc.edu.cn/ggl/f78e3127bc51418097f64a8ba33fc87f.htm
    理由：r1=创新杯官方申报公告，含完整时间、流程、要求 | r2=创新杯专项赛直接相关，含申报要求与截止时间，但非小创或大创通 | r3=明确创新杯专项赛截止时间，未覆盖主赛及大创
  - row_no=177 s1=1 s2=3 s3=3 final=3 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=https://irm.ruc.edu.cn/publish/irm/xydt/tzgg/1741b25cb8294a80926b6de6d312339e.htm
    理由：r1=主题为薪火杯学院选拔赛，虽提及创新杯但非校级直接通知 | r2=直接提供创新杯相关申报内容及时间安排，但非大创或小创公告 | r3=明确创新杯院级选拔提交及推荐时间，非全校通知
  - row_no=187 s1=1 s2=4 s3=3 final=3 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=https://irm.ruc.edu.cn/xydt/tzgg/1741b25cb8294a80926b6de6d312339e.htm
    理由：r1=主题为薪火杯，创新杯仅作推荐目标提及，非直接申报通知 | r2=直接提供创新杯申报通知、作品提交要求及具体时间安排 | r3=明确院内提交与创新杯推荐时间，非校级完整公告
  - row_no=190 s1=4 s2=3 s3=2 final=3 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=http://youth.ruc.edu.cn/ggl/03ff9ecb516a470cbfbc146721e7a8d2.htm
    理由：r1=创新杯官方申报公告，含时间、流程、提交要求，完整匹配查询 | r2=直接发布创新杯竞赛启动与申报规则，但未提供具体申报时间安排 | r3=提供创新杯申报公告，未列明确日期或截止时间
  - row_no=191 s1=0 s2=2 s3=2 final=2 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=http://info.ruc.edu.cn/xsfz/txfc/hdyg/029ecc738d7d4906b53b6d94a1edcf07.htm
    理由：r1=正文内容缺失，仅有占位时间，无申报实质信息 | r2=创新杯通知相关，但正文缺少申报要求和具体时间安排 | r3=为创新杯竞赛通知，但未给出明确申报时间
  - row_no=200 s1=1 s2=3 s3=3 final=3 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=http://sard.ruc.edu.cn/xysy/tzgg/44911b22dbf546e499c76b0f02648062.htm
    理由：r1=院级预选赛通知，非创新杯直接申报通知 | r2=通知直接涉及创新杯申报，并提供具体流程与时间；但主要为学院新 | r3=明确创新杯院内推荐及申报时间，非校级完整公告
  - row_no=201 s1=4 s2=3 s3=2 final=3 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=http://info.ruc.edu.cn/xwgg/xygg/773cd4d8645b4937bface3e3e525521d.htm
    理由：r1=官方大创申报通知，含完整时间和流程，完美匹配查询需求 | r2=直接包含大创项目申报要求和时间安排，但未涉及创新杯小创公告 | r3=明确给出大创申报截止时间，未涉及创新杯小创
  - row_no=208 s1=3 s2=4 s3=2 final=3 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=http://jiaowu.ruc.edu.cn/gnsz/sylb/tzggconfig/47d287090060487a8dd8f70d79dd5488.htm
    理由：r1=完整覆盖大创申报通知和时间安排，但未涉及创新杯/小创 | r2=直接发布本科大创立项通知，含申报流程与具体时间安排 | r3=明确给出大创申报时间，未提供创新杯公告时间
  - row_no=244 s1=2 s2=1 s3=3 final=2 query=site:ruc.edu.cn 大创 申报 通知 时间 / site:ruc.edu.cn 创新杯 小创 公告 时间 url=http://youth.ruc.edu.cn/ggl/3a76b0a7fe0c4aaba4136567f5484add.htm
    理由：r1=创新杯官方公告含时间，但是评审通知非申报通知 | r2=涉及创新杯评审时间，但非申报通知或申报安排 | r3=小创官方评审公告，明确公示及获奖名单发布时间
  - row_no=263 s1=4 s2=2 s3=2 final=2 query=人大 室外体育场地 借用申请 办理部门 url=https://isc.ruc.edu.cn/afwdxfl/gr/xsfw/index14.htm
    理由：r1=明确显示综合服务中心办理室外体育场地借用申请 | r2=列出室外体育场地借用办事指南，但未说明办理部门 | r3=列出场地借用申请及办事指南，但未明确办理部门
  - row_no=265 s1=0 s2=4 s3=2 final=2 query=人大 室外体育场地 借用申请 办理部门 url=http://assets.ruc.edu.cn/hqgl/zlxz2/7f0299ea2a7c4be999d72d220e8e9c6c.htm
    理由：r1=正文基本为空，仅有标题和日期，无实质内容 | r2=标题明确为室外场地申请表，且标注资产与后勤管理处 | r3=有室外场地申请表，未明确体育场地借用办理部门
  - row_no=271 s1=3 s2=4 s3=2 final=3 query=人大 室外体育场地 借用申请 办理部门 url=https://bwb.ruc.edu.cn/bszn/xyzxgl/xysnwcdsysq/index.htm
    理由：r1=提供申请流程和办理部门信息，但非专门体育场地且联系方式缺失 | r2=说明室外场地借用申请流程及需联系确认的场地主管部门 | r3=列出室外场地申请相关部门，未明确体育场地办理部门
  - row_no=291 s1=4 s2=2 s3=2 final=2 query=人大 室外体育场地 借用申请 办理部门 url=https://tiyu.ruc.edu.cn/qthd/cgss/index.htm
    理由：r1=直接提供体育部及室外场地预约电话和借用信息 | r2=列出多处室外场地及预约电话，但未说明借用申请办理部门 | r3=提供室外场地预约电话，未明确借用申请办理部门
  - row_no=295 s1=4 s2=1 s3=2 final=2 query=人大 室外体育场地 借用申请 办理部门 url=https://isc.ruc.edu.cn/bmfwa/tyb/7cca0fce79204957be7e611f79be5da2.htm
    理由：r1=标题明确给出办理部门综合服务中心，主题完全匹配，包含办理全要 | r2=主题与场地借用申请相关，但未提供办理部门信息 | r3=业务名称完全匹配，但未明确办理部门
  - row_no=347 s1=3 s2=1 s3=2 final=2 query=人工智能生成图片 著作权 独创性 作者署名权 信息网络传播权 北京互联网法院 url=http://lti.ruc.edu.cn/sy/xwdt/rgznyfz/0d3ca78cf80242258118e15f9feb2d88.htm
    理由：r1=直接讨论AI生成物著作权、独创性，明确提及北京互联网法院，覆 | r2=讨论人工智能生成物版权及北京互联网法院观点，但未涉及图片及所 | r3=讨论AI生成物版权标准及北京互联网法院观点，未涉及具体侵权认
- inaccessible 判 0 样本：26 条
  - row_no=5 reason=tls_error url=https://news1.ruc.edu.cn/news/focus/22947.html
  - row_no=13 reason=tls_error url=https://news1.ruc.edu.cn/news/campus/wide-angle/27439.html
  - row_no=24 reason=tls_error url=https://news1.ruc.edu.cn/news/focus/27486.html
  - row_no=38 reason=tls_error url=https://news1.ruc.edu.cn/news/focus/46638.html
  - row_no=39 reason=tls_error url=https://news1.ruc.edu.cn/news/focus/26002.html
  - row_no=44 reason=tls_error url=https://news1.ruc.edu.cn/news/campus/buchu/25711.html
  - row_no=100 reason=tls_error url=https://news1.ruc.edu.cn/zhongyangbaxiangguidingjingshen/redianyaowen/106439.html
  - row_no=109 reason=tls_error url=https://news1.ruc.edu.cn/zhongyangbaxiangguidingjingshen/redianyaowen/108757.html
  - row_no=124 reason=tls_error url=https://news1.ruc.edu.cn/zhongyangbaxiangguidingjingshen/xuexidongtai/107065.html
  - row_no=148 reason=tls_error url=https://news1.ruc.edu.cn/news/communication/23533.html
  - row_no=157 reason=tls_error url=https://news1.ruc.edu.cn/news/campus/department/64047.html
  - row_no=171 reason=tls_error url=https://news1.ruc.edu.cn/news/media/86979.html
  - row_no=186 reason=tls_error url=https://news1.ruc.edu.cn/news/campus/department/29662.html
  - row_no=193 reason=http_502 url=http://www.sard.ruc.edu.cn/xysy/tzgg/96dd17b04ebe42569b4ca6e2f184c14d.htm
  - row_no=235 reason=tls_error url=https://news1.ruc.edu.cn/news/communication/2181.html
  - row_no=238 reason=tls_error url=https://news1.ruc.edu.cn/news/media/69364.html
  - row_no=239 reason=http_502 url=http://www.sard.ruc.edu.cn/xysy/tzgg/44911b22dbf546e499c76b0f02648062.htm
  - row_no=252 reason=tls_error url=https://news1.ruc.edu.cn/news/campus/department/47965.html
  - row_no=286 reason=tls_error url=https://news1.ruc.edu.cn/news/campus/department/18515.html
  - row_no=313 reason=tls_error url=https://news1.ruc.edu.cn/news/media/45101.html
  - row_no=317 reason=tls_error url=https://news1.ruc.edu.cn/news/campus/buchu/73529.html
  - row_no=329 reason=tls_error url=https://news1.ruc.edu.cn/news/media/96941.html
  - row_no=331 reason=tls_error url=https://news1.ruc.edu.cn/news/media/91001.html
  - row_no=335 reason=tls_error url=https://news1.ruc.edu.cn/news/campus/buchu/73983.html
  - row_no=345 reason=tls_error url=https://news1.ruc.edu.cn/news/media/105881.html
  - row_no=346 reason=tls_error url=https://news1.ruc.edu.cn/news/media/92265.html
- **ALARM：0 分占比 < 40%**；先看下面 20 条非 0 样本，不自动调分。
  - row_no=2 rel=1 query=中国人民大学本科生体质健康测试安排及毕业要求 url=https://www1.ruc.edu.cn/news/campus/wide-angle/27439.html
