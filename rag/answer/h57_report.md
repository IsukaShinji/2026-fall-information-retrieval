# H57：作业 2 四条关键词查询实测

- 结论：`/search` 4/4 均 HTTP 200，`semantics` 全为 `AND`；`/ask` 为 `answered 3 / refused 1 / degraded 0`。
- 唯一拒答 H57-02 为 `generator_insufficient`；其 `/search` top-5 已含“专任教师/博士后”研究方向内容，判为 **chunk boundary（切片/引用未覆盖）**，不是语料缺口。
- 附带观察：H57-03 的 top-5 第 3/5 条为 `grs.ruc.edu.cn` 与 `gs.ruc.edu.cn` 镜像重复；`/ask` 已 `answered`。

## 对照表

| qid | query | ask status | reason | citations | 首条 pub_date | 人工归因 |
|---|---|---|---|---|---|---|
| H57-01 | 中国人民大学 推免生 接收 报名通知 | answered | - | 5 | 2025-06-30 | 正常回答 |
| H57-02 | 高瓴人工智能学院 教师 研究方向 | refused | generator_insufficient | 5 | 2026-04-23 | `generator_insufficient`；top-5 含答案内容，属 chunk boundary |
| H57-03 | 中国人民大学 校际交换生 申请 通知 | answered | - | 5 | 2017-03-13 | 正常回答；top-5 有镜像重复 |
| H57-04 | 中国人民大学 本科生 奖学金 评审条件 | answered | - | 5 | 2022-09-26 | 正常回答 |

## H57-01 `/search` top-5
1. `2026` 中国人民大学和平与发展学院2027年推免生接收工作报名通知 — `http://pd.ruc.edu.cn/zspy/zsxm/8753e0cda27143efa836a3f834ea5861.htm`
2. `2026` 中国人民大学教育学院2027年推免生接收工作报名通知 — `http://soe.ruc.edu.cn/info/1130/3890.htm`
3. `2025` 中国人民大学外国语学院2026年推免生接收工作报名通知 — `http://fl.ruc.edu.cn/sy/xwtz/tzgg_s/4249b8639fb74814ac3a6b005c6b2e9c.htm`
4. `2026` 中国人民大学2027年接收优秀应届本科毕业生免试攻读研究生工作办法 — `http://pgs.ruc.edu.cn/info/1062/3625.htm`
5. `2025` 中国人民大学2026年接收优秀应届本科毕业生免试攻读研究生工作办法 — `http://pgs.ruc.edu.cn/info/1062/3473.htm`

## H57-02 `/search` top-5
1. `2020` “智能信息检索与挖掘”年度研究进展研讨会在我院召开 — `https://ai.ruc.edu.cn/xwgg/xyxw/20200814001.html`
2. `2019` 高瓴人工智能学院专职研究员招聘启事 — `https://ai.ruc.edu.cn/xwgg/xygg/20191030001.html`
3. `无日期` 博士后队伍_中国人民大学高瓴人工智能学院 — `https://ai.ruc.edu.cn/szdw/bshdw/index.htm`
4. `无日期` 专任教师_中国人民大学高瓴人工智能学院 — `https://ai.ruc.edu.cn/szdw/zrjs/index.htm`
5. `2023` 高瓴人工智能学院“AI学术市集”顺利举办 — `https://ai.ruc.edu.cn/xwgg/xyxw/20230427101.html`

人工核对：第 4 条段落含赵鑫“信息检索与自然语言处理”、窦志成“智能信息检索、智能体、大模型检索增强”等方向，第 3 条也列博士后研究方向；故不是 corpus gap，而是引用/切片未覆盖。

## H57-03 `/search` top-5
1. `2017` 关于选拔2017年秋季派出第二、三批校际交换生（研究生）的通知 — `http://sf.ruc.edu.cn/sylm/gg_sy/gg/93ced5697428437f9aec35880e0f737b.htm`
2. `2017` 关于选拔2017年秋季派出第四批校际交换生（研究生）的通知 — `http://sf.ruc.edu.cn/sylm/gg_sy/gg/8cad3154081b44ffa48d3198bdff605e.htm`
3. `2025` 关于2025-2026学年秋季学期选拔赴境外校际交换研究生的通知 — `http://grs.ruc.edu.cn/info/1017/3241.htm`
4. `2025` 关于2024-2025学年春季学期选拔赴境外校际交换研究生的通知 — `http://grs.ruc.edu.cn/info/1017/3148.htm`
5. `2025` 关于2025-2026学年秋季学期选拔赴境外校际交换研究生的通知 — `https://gs.ruc.edu.cn/info/1017/3241.htm`

## H57-04 `/search` top-5
1. `2025` 高瓴人工智能学院2025年本科生综合类奖学金评审通知 — `https://ai.ruc.edu.cn/xwgg/xygg/20250919001.html`
2. `2013` 关于启动2012-2013学年吴玉章奖学金、宝钢奖学金评审工作的通知 — `https://irm.ruc.edu.cn/xydt/tzgg/29604ebf80e947b4a8872bd1e15aee1c.htm`
3. `2022` 通知公告_中国人民大学哲学院 — `https://phi.ruc.edu.cn/xwtz/tzgg/6ed478495ed7402cb9466eb5201c2697.htm`
4. `2025` 通知公告_中国人民大学哲学院 — `https://phi.ruc.edu.cn/xwtz/tzgg/a0b454101c724d04bd73034424693460.htm`
5. `2022` 中国人民大学经济学院 — `http://econ.ruc.edu.cn/dtjs/dtdt/693db1fd23154f39a82810f40091acad.htm`

复跑：`bash rag/current/run.sh --port 8765`；`curl -sS --get --data-urlencode 'q=高瓴人工智能学院 教师 研究方向' http://127.0.0.1:8765/search`。
