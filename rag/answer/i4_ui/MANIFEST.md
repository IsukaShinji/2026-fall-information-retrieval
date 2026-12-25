# I4+P5 独立演示副本清单

> **I4+P5 独立演示副本，含 /attachments、句级高亮、两段进度、PR 与页脚文案对齐；非 rag/current 交付基线，不得用于硬指标复现。**

- **2026-12-19 演示前端 v2 升级（仅改 `static/index.html` 单文件）**：升级为「人大红宣纸 / 学术暗夜」双主题（`localStorage` 记忆），问答态 sticky 双栏工作台 + 动态 SVG 证据溯源连线 + 左栏「本次核验摘要」（`unsupported_claim` 明确展示未通过/缺引用句数），顶部四阶段真实遥测带（检索/生成/裁判耗时、模型与独立裁判、机制触发徽章、三态印章），搜索态 7:3 透视侧栏（检索遥测、校内子站分布筛选含占比条、发布年份柱状图），补齐 `*.ruc.edu.cn` 子域中文映射（含 `v: '微人大'`、`gaoli: '高礼研究院'` 等，未命中直显 hostname，删除“子站”拼接），15 组 H42 实体树消歧规则抽屉，**首页内嵌 5 组功能标签演示区（覆盖 13 条去重样例，零内部编号）**，搜索结果标题/摘要关键词高亮。零外网 CDN；`server.py`、检索/排序/评测逻辑与 `rag/current` 冻结基线零改动。`static/index.html` v2 初版 SHA-256 `934cd52c302aa622a5008166d5d7b280e6cdd2248c20e3d041fc1f13c0f46216`（103,400 B / 2,385 行）；经下方 Tier 1 + Tier 2 审计修复后最终为 `aaccb14a513f359a3506f5b960a790e422af8c0afda6cfa76ba4c076dff5ccc7`（115,894 B / 2,682 行）。
- **2026-12-19 前后端审计修复（Tier 1 + Tier 2-A/2-B）**：后端 `server.py` 透传只读 `and_hits`（不改排序）；`/attachments` 改 `Q.b2.decode_html` 解码 + 百分比文件名 `unquote` + 缓存命中返回副本 + 404 改 `attachment_source_missing` 不泄露路径；`/page` `_SafeRedirectHandler` 拒绝非 `*.ruc.edu.cn` 重定向；`date_fields_many`/`page_class_many`/`snippet` 读库异常或 `pconn is None` 不写缓存；`self_judge` 统一为 `judge_model == LLM_MODEL.strip()`；`URLError.reason` 超时归类 `timeout`；`parse_llm_content` 引用开头 `[n]` 不误入 JSON；`parse_judge_output` 剥离 `<think>` 并首尾 `{}` 回退；`call_llm` 空内容记 `empty_content` 并按 `retries` 重试；无引用结构性引语免误拒、`lexical_guard` 纳入标题、空 `claim_terms` 放行 judge。前端 `static/index.html`：`showDegraded` 不再被 `renderResults` 隐藏且复用候选；SVG 连线平滑滚动重绘/`hideLinkVisual`/CSS 变量/弱引用琥珀色/终点 clamp；`queryTokens` 独立年份与英文数字、不跨数字拼词，区间合并高亮；OR 说明条按 `and_hits` 三态并改淡灰、OR 徽章金色；`AbortController`+`requestSeq`、`pushState`+`popstate`；附件缓存失败回删与防重复；长条款 `…`+展开/收起；`unsupported_claim` 折叠诊断明细与拒答证据高亮；年柱按钮联合筛选、卡片 `hidden` 过滤、同题重复页折叠；暗色 `--red-fill`/`--muted`、`:focus-visible`、场景标签键盘导航、抽屉焦点归还、窄屏细节与标签白名单。`server.py`（Tier 1/2 审计后、M3b 前）SHA-256 `fa2fc51bce6d83e3a721135c320b59a0fa3d6f01ff8ada5f3005aa9a1a0f06e3`（147,342 B）；`static/index.html` SHA-256 `aaccb14a513f359a3506f5b960a790e422af8c0afda6cfa76ba4c076dff5ccc7`（115,894 B / 2,682 行）。
- **2026-12-19 `/search` 专用 M3b 标题词覆盖提权（带降权豁免，仅非基线演示副本）**：`server.py` 新增 `rerank_search_docs_title_cov(rows, used, penalized_shas=None, weight=0.30, min_cov=0.60, min_terms=3)`；仅在 `/search` 的时间/短语/实体树/实体冲突重排之后、`dedupe_search_rows` 之前调用。`len(used)<3` 或归一化后有效词项 `<3` 时原样返回；对非空标题且不在 `penalized_shas`（时间重排后分数变差的行 + `entity_meta['conflicts']`）内的候选，按 `cov = 命中词项数/词项数`（`cov>=0.60`）以 `factor = 1.0 + 0.30*cov` 调整得分（负分乘因子更靠前）；`boosted==0` 原样返回，否则按 `(score, 原序)` 稳定排序，跳过降权/空白标题行并计 `skipped_penalized`；`/search` payload 增量返回 `title_cov_rerank`。`/ask`、`retrieve_for_ask`、`rag/current`、检索/生成/评测基线零改动，仅本演示副本启用。离线 4 断言通过：正常提权 `-12.0→-15.6` 越过 `-14.0`；豁免 `skipped_penalized=1` 且无豁免反证 `-14.3`；短查询 `changed=False`；空标题跳过。`server.py` SHA-256 `7a83ba0a1b9897600b7e5b00b99cf7f480eeb9ed1ddafe4e32d7e4fa48782aea`（150,071 B / 3,388 行）；`static/index.html` SHA-256 `aaccb14a513f359a3506f5b960a790e422af8c0afda6cfa76ba4c076dff5ccc7`（115,894 B / 2,682 行）。`MANIFEST.md` / `SHA256SUMS` 最新哈希见 `rag/SUBMIT.md` 与 `交接_I阶段_入口.md`。
- **2026-12-19 晚二轮前端三项修复（仅 `static/index.html`，非基线演示副本）**：1）健康状态竞态修复：`requestJson(path, timeoutMs, options = {})` 新增 `trackActive = options.trackActive !== false`，仅在 `trackActive` 为真时写入/清理 `activeController`；`initHealth()` 以 `requestJson('/health', 8000, { trackActive: false })` 调用，避免加载期 `/health` 覆盖 `activeController` 导致用户查询被误 abort 或红点卡死；成功分支先 `remove('err')` 再 `add('ok')`，失败分支先 `remove('ok')` 再 `add('err')`；新增 `ensureHealthOnline()` 在任意 `/search` 或 `/ask` 成功返回后自动重试 `/health` 恢复绿点，`#healthBox.err` 点击重试且 `cursor: pointer`。2）场景与子域：`SCENARIO_TABS` 的 `时效与历史` 首位新增 `商学院 2027 MPAcc 简章`（`问答·最新`，该组 3 条顺序为 最新→过期标→历史；5 组共 16 条展示项 / 14 条去重样例）；`SUBDOMAIN_DEPTS` 新增 `mpacc: '商学院 MPAcc'`。3）未来年与跨期口径：新增 `CORPUS_CUTOFF = '2026年10月23日'` 与 `hasFutureYear(q)`（`/(?:202[7-9]|20[3-9]\d)\s*年?/`）；`refuseReasonDetail(data, query)` 对 `time_sensitive` 及未来年 `generator_insufficient`/`no_evidence` 返回“语料采集截止于 2026年10月23日……跨期活动……主动拒答”，`unsupported_claim` 精细文案不变；`renderVerifySummary` 在 `answered` 且未来年时追加 `快照口径：语料截止 2026-10-23（跨期后续变动以官网为准）`，不拦截作答。`server.py` 未改动（仍 `7a83ba0a1b9897600b7e5b00b99cf7f480eeb9ed1ddafe4e32d7e4fa48782aea`，150,071 B）；`static/index.html` SHA-256 `d73646cf986b7826b4038c6c2681e02386acb50ee42082e694893463089f35e1`（117,447 B / 2,713 行）。
- **2026-12-19 晚轻收尾（仅 `static/index.html` 样例与子域微调，非基线演示副本）**：`SCENARIO_TABS` 的 `时效与历史` 首位由「商学院 2027 MPAcc 简章」替换为已过 I1 实测必答的 `p2-014` 样例 `数字人文 2026-09 活动时段`（`问答·最新`，q=`数字人文研究中心2026年9月19日活动分为哪些时段，参加者全天最多可选几场？`；该组仍为 3 条 最新→过期标→历史，5 组共 16 条展示项 / 14 条去重样例）；`SUBDOMAIN_DEPTS` 新增 `dh: '数字人文研究中心'`，保留已有 `mpacc: '商学院 MPAcc'`；上一轮红点自愈修复与 `CORPUS_CUTOFF`/`hasFutureYear` 逻辑未动。`server.py` 未动（仍 `7a83ba0a1b9897600b7e5b00b99cf7f480eeb9ed1ddafe4e32d7e4fa48782aea`）；`static/index.html` SHA-256 `33b443a748fa4dcae3d705a1960f26ffdef202ec1c74716181efdcbe5b62b309`（117,465 B / 2,713 行）。

- 产品版本：**v1 + H2/H2b 时间意图与相对降权 + H4.1 `/ask` 时间元数据 + H5a–H5f 解析与护栏修复 + H5g 性能收口 + H5h 运行护栏 + H5i judge key/前端 400 + H5j 相对年跨词修复 + H7 实体约束降权 + H7.1 实体边界修复 + H7.2 实体掩码收口 + H7.3 法律专业规范名 + H9 可配置候选池 + H10 压测 + H11 启动预热 + H12 哈希口径 + H13 启动索引校验 + H14 版本号收口 + H15/H16 文档收口 + H17 `/page`/`/archive` 本地存档 + H18 sha1 信任边界/域名白名单/无正文回退/405 回退 + H19 来源直链统一与哈希收工 + H20 非确定性验证 + H21 MANIFEST 校正与 run.sh -B 禁写 pycache + H23 短 query 标题短语加权 + H24 实体树分级降权 + H25 list_page 减半降权 + H26 短 query 内容核查与无单位降权 + H29 多 root 豁免与 judge 去重试 + H30 生成 1 次重试/judge 0 次 + H33 list_page 时间 0.9/空标题后置 + H34 page_class 平均段长/诊断清零 + H38-C1 分号误杀修复 + H38-C3 版本收口 + H41 跨引用分号/镜像去重/100 秒前端 + H46 代码注释 + H47-B3 `/ask` 60 字 + H48/H49 来源卡分区与同文档标注 + H50 最终验收 + H51 短语/实体互斥 + judge 45s + H58 `/ask` 邻段扩展 + H59 `/search` 完全同文去重 + H60 demo 第 7 条改 answered + H61 最终验收 + H62 全量因子/去早退/邻段 500**；默认 prompt **v1**（`RAG_PROMPT_VERSION` 未设）。H46 server `c205322a…`（仅 docstring/注释；逻辑 token 未变；H41 沿革 `3d436cd1…`；VERSION `h38c-20261127` → `h41-20261128`；H38-C3 `b048f3fb…`；H38-C1 splitter `1c6b3d9c…`）；entity_tree `1eec0e77…`；H19 index `7162d14a…`；H21 run.sh `07d84e95…`。
- **2026-12-14 封板工程修复**：本副本 `server.py` 同步增加 `RAG_PROJECT_ROOT` → 逐级父目录 → `cwd` 逐级父目录 → 旧路径兜底的 PROJECT 探测；启动预检补 `~/search3_work/rag/c0/c0_build.py`；缺 LLM key 时打印告警并以离线模式启动（`/health`、`/search` 200，`/ask` 返回 200 `degraded` / `llm_not_configured`）；`run.sh` 同步不再 exit 2；`run_demo.sh` 日志改写到 `${RAG_DEMO_LOG:-$HOME/search3_work/rag/logs/i4_ui_run.log}`（sha256 `a1342449dd26829f6867ea25c998f0a1c843a5d85e3bceb05ecb169ff4119ba5`）。**仅工程可移植性/离线启动修复，未改动任何检索与评测逻辑**（检索、排序、打分、prompt、核验与评测逻辑均未改动）。
- H47-B3–H61：`/ask` 实体树上限 16→60；H48 来源卡按答案引用分区；H49 同文档多段标注；H50 最终哈希验收（13 指标，2 项低于基线，详见 `rag/answer/h50_report.md`）；H51 冲突文档短语 factor 封顶 1.0、h7_3 离线链路补 phrase/tree、judge 45s（`LLM_JUDGE_TIMEOUT`，默认 45，retries=0）、VERSION `h51-20261128`；H54 前端 OR 提示/日期未知/拒答记忆；H55 `/search` 回传 `semantics`；H58 `/ask` 选中段落后吸收同 sha1 下一段，合并正文 ≤800 字，仍保留 5 条 citation；H59 `/search` 输出前按 simhash 完全相同且正文 Jaccard≥0.95 去完全同文，保留高分项并从 50 候选池顺延补足。H51 实体 `6/6`、dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、answered `16/18`、support `1.0`、judge P95 `23283.669 ms`；H58 support `51/51`、judge P95 `28579.742 ms`（基线 `1.2275×`）、邻段扩展后 answered `16/24`；H59 H57-03 镜像单条、结果 10 条、dev `14/17`、MRR `0.5343`、F0 `4/4`；H60 `rag/demo.md` 第 7 条预期改 answered；H61 server `efdfbb58…`、index `1faf72a2…`，answered `16/18`、时间 `10/10`、F0 `4/4`、demo `8/8` 差异 0、实体 `6/6`，支撑见 `rag/answer/h61_report.md`。
- H62：`rerank_search_docs`、`rerank_search_docs_entity_tree`、`rerank_search_docs_entities` 删除 visible 早退；time/phrase/tree/entity 对 top-50 全量计算后再 dedupe 与补位；`ASK_ADJACENT_MAX_CHARS=500`；纯函数实体扫描 LRU；dev `17/18`、support `1.0`、dev `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、demo `8/8`、实体 `6/6`、p95 `287.74 ms`。
- prompt v2：`failed_experiment` / `retracted` / `should_not_be_demoed`，不进入本目录。
- 运行副本：本目录是 I4+P5 独立演示副本；不承诺与 `~/search3_work/rag/app/` 同哈希，不得用于 `rag/current` 硬指标复现。
- H23：≤16 字短 query 的标题短语加权；title 命中 `×1.6`、body `×1.1`、都不含 `×0.85`；仅 content_page，与时间/实体因子连乘。
- H24：实体树 `entity_tree.json` 15 个父单位 / 70 个去重节点 / 103 条词项；content_page `exact 1.0 / 同院 0.7 / 其他 0.6 / 无单位 0.9`；仅 ≤16 字短 query。
- H25：list_page 不再豁免，改为减半降权 `exact 1.0 / 同院 0.85 / 其他 0.75 / 无单位 0.95`；content_page 系数与排序公式不变。
- H26：短 query 内容核查确认 H25 top-5 第 2–4 名为无关文献；content 无单位改 `0.65`、同院改 `0.75`，list 无单位改 `0.8`，其他系数不变；`东方女子学堂招生简章` top-5 为 目标 → 徐悲鸿 → 优雅女子学堂 → 日语系 → 曲江尔雅。
- H29：查询侧命中 ≥2 个不同 root 时 `multi_root=true`，实体树 factors 全 1.0；`金融`/`法律` 使用最小 query-side 提示映射到财政金融/法学院，文档侧不新增树节点；`call_llm` 取消第二次重试，单次 `LLM_TIMEOUT=30s`。
- H30：`call_llm` 增加 `retries` 与每次 attempt 的 `http_status/elapsed_ms/error`；生成传 `retries=1`，judge 传 `retries=0`；默认二元返回兼容旧脚本，内部 `call_llm_with_attempts` 返回三元；`/ask` 回传 `generation_attempts/judge_attempts`，访问日志同步记录。
- H33：list_page 时间降权 `0.9`（content 仍 `0.8`，仅 explicit/recency 且有效日期 `<2020`）；空/纯空白标题在 `/search` 与 `/ask` 稳定后置并标“无标题”，重编号不删证据。
- H34：`page_class` 对多段页增加 `avg_len=total/count`，`<80` 判 `list_page`；时间早退分支清零 `list_downweighted`；VERSION `h34-20261126`。H32-008 实测均值 `171.2`，按题定阈值未改判。
- H2：`parse_time_intent` 纯正则/词典；只对查询期 top-50 文档降权 `TIME_FACTOR=0.8`；`list_page`、无日期、`suspect_future` 永不降权；`historical`/`none` 不降权；目标年全 >2026 且无该年有效发布日期时走未来年护栏。
- H2b：explicit 的 title 年份先按 `intent.years` 精确命中，无精确命中再接受 `years±1`；命中即 in_window、不降权；否则按 pub_date。
- H4.1：`/ask` 的 answered/refused/degraded payload 均回传 `time_intent/time_changed/time_reordered/time_meta`，与 `/search` 对齐；排序、评分、prompt 未改。
- H5a：标题年份带数字边界；解析优先级 explicit > relative > current > historical；补 `年度/届/19xx`；未来年 title 命中不降权；单段 ≥800 字算 content_page；非法日期年份安全降级。
- H5b：学年区间补全中间年（≤5）；单点查询只匹配标题区间 start；`historical_upper`/`since` 按上/下界降权；recency 跳过 `intent.years` 文档。
- H5c：裸年区间也展开；区间查询标题只比 start；recency 保护扩到 window/title_hits；上限/下界多表达合并；标题 20xx 限 2000–2035，19xx 需“年”后缀。
- H5d：标题单点年份与查询 `years` 取交集，区间只认 start；upper 取 max、lower 取 min 并联合生效；查询区间必须有年/学年/年度或学期上下文；标题裸年排除金额/名次/编号/届等量词；`今年以前/之前` 归 current。
- H5e：`lower<=upper` 时上下界取交集，`upper<lower` 保持并集；标题年份支持“届”；since+recency 跳过 `year>=lower`；explicit 不把边界年混入 years，并在原窗口上叠加日期边界过滤；区间首年可带“年”。
- H5f：标题命中的文档不被 upper/lower 二次降权；upper/lower 与 explicit 窗口无交集时跳过边界过滤，只按明确点年份重排。
- H5g：`/ask` 与 `/search` 共用 `fast_query+Q.search`；日期四字段单连接批量读取；visible 早退清零 `downweighted`；正 BM25 用 `/factor`；查询表达式 LRU 2000；`eval.sh --skip-e2a` 不读 test。
- H5h：judge 请求实际使用 `RAG_LLM_JUDGE_BASE_URL or RAG_LLM_BASE_URL`；`/ask` 前端 150s 超时；启动 `--date` 缺失 exit 4；纯符号查询 400；`--skip-e2a` 默认写 `eval_out_skip_e2a`；前端年份限 2000–2026。
- H5i：judge 使用 `RAG_LLM_JUDGE_API_KEY or RAG_LLM_API_KEY`；`JUDGE_BASE` 与独立 key 同时存在才算 `cross_provider`，缺 key 记 `same_key`；`/ask` 的 400 显示“查询无有效词项，请换一种问法”且不降级；下划线 `___` 与纯标点一样 400；19xx 前端 badge 仍“年份未知”。
- H5j：相对年匹配先 mask `TIME_UPPER_RE`，不得跨越 4 位年份；`去年发布的2020年以前规定` 的 upper 保持 2020，`去年报到之前` 仍为 2025；`run.sh` 恢复调用方传入的 judge key/base/model，不被 `.env` 覆盖。
- H7：纯词典抽取学历（5）/专业方向（28）/学院（25）；只对 `content_page` 的标题+首段做同类冲突判定；同类只含其他实体且不含 query 实体时复用 `TIME_FACTOR=0.8` 降权，不硬过滤；仅学院名不单独触发；`current`/`historical` 时间意图不叠加实体因子。
- H7.1：`研究生`改为上位词、不参与学历冲突；学历仅 `本科/硕士/博士` 互斥，标题明确学历优先；`推荐免试`等同`推免`；学院名最长优先掩码，保险/统计/法律/新闻加语境排除；实体扫描扩到标题+前两段；`current`/`historical` 只关闭时间降权、不关闭实体；`/search` visible 范围无冲突时早退并清零 `downweighted`。
- H7.2：`推免`退出实体词表且别名不参与冲突；学院名全部先掩码，纯学院查询走 `college_only`；`法律硕士(非法学/法学)`与本科类法律括号专业分别识别；`entity_text_many` 用 `ROW_NUMBER()` 每条仅取前两段；实体冲突允许 query major 命中文档学院上下文，避免统计学院通知被页面法硕链接误判。
- H7.3：`法律硕士（非法学/法学）`与`法律（非法学/法学）`统一规范为 `法律(非法学)` / `法律(法学)`；删除词表中的“法律硕士”冗余项与无引用的 `ENTITY_ALIASES`。
- H9：新增 `RAG_DOC_TOP_K`，默认 50；`/ask` 文档召回与 `/search` 时间/实体重排池读取该值。A/B 验证 100 档 dev hit_any 与 MRR 下降、时间专项回归，判定扩池无收益，运行默认仍为 50。
- H10：`/search` 50 查询×3 全 200、无空结果，P50 `371.671 ms` / P95 `807.600 ms` / max `1316.075 ms`，26/150 超 500；`/ask` 20 条 answered 9 / refused 11 / degraded 0，无 5xx、无超 60 s。
- H11/H11.1/H11.2：启动预热 3 条固定检索 + 静态词表 `warmup_terms.txt`（164 行去重、155 df）。H11.2 冷态 P50 `470.961` / P95 `705.806` / max `743.368 ms`（3/10 超 500），热态 `335.756/421.275/444.225 ms`（0/10）；启动含预热 `6.487 s`，`RAG_WARMUP=0` 为 `597.703 ms`。
- H12：删除项目与运行区全部 `__pycache__`；哈希口径区分有效条目与注释，复验 47 份清单 423 条有效、423/423 OK、注释 1 条。
- H13：`rag/run.sh` 改为转调 `rag/current/run.sh`；`main()` 缺 doc 索引 exit 3，`run_warmup` 不再被外层吞异常；H13 时 `/health` 版本为 `h11_2-20261125`，H14 起为 `h13-20261125`；48 份清单 440 条有效、440/440 OK。
- H14：词表口径收口为学历 `3` / 专业 `30` / 学院 `29`（H7 初版 `5/28/25`）；在 `9fca8b2b…` 上同哈希回归 dev doc17 `14/17`、MRR `0.5343`、时间 `10/10`、F0 `4/4`、h7_3 `29/29`+`6/6`；VERSION 改 `h13-20261125`。
- H15/H16：H15 文档去数字化与三处指向修正；H16 将 `rag/g2/报告_期末项目.md` 更新到 H14 口径；两目录补 `SHA256SUMS`。
- H17：新增 `/page?sha1=` 在线优先跳转与 `/archive?sha1=` 本地存档页；dev-001 五条引用中 4 条落存档、1 条回原站；来源卡加“本地存档”直链。
- H18：`/page` 只信 sha1（从 doc 表取规范 URL，不再信任 `url` 参数）；仅 `ruc.edu.cn`/`*.ruc.edu.cn` 发探测；`/archive` 对 para 无行文档回退 doc 并返回 200 提示页；HEAD 405/501 回退一次 GET，在线 TTL 600s、离线 60s；VERSION `h17-20261125`。
- H19：来源卡 `linkTitle` 去掉 `&url=`，与搜索卡统一；完整 query answered/5 citations/3 claims，短 query 记录召回漂移；全仓 54 份 479 条有效。
- H20：非确定性验证，`temperature=0`、无 `top_p`/`seed`；短 query 与完整 dev-001 各 5 次，answered `10/10`、unsupported `0/10`；全仓 55 份 482 条有效。
- H21：23:36 日志溯源与 MANIFEST/run.sh 修正；`run.sh` 加 `-B`，起服不再生成 `__pycache__`。
- `/page`：`curl -s -o /dev/null -w '%{http_code} %{redirect_url}\n' 'http://127.0.0.1:8765/page?sha1=01ac9e54030043d3d56ab9ef8685b70383fa01d5'`
- `/archive`：`curl -s 'http://127.0.0.1:8765/archive?sha1=c3d81c82e0356104cce732c1b1ef5ce25fb25df3' | grep -c '该页原站无可提取正文'`
- H18：`~/search3_venv/bin/python rag/h18/h18_regress.py`
- H19：`python3 rag/h19/h19_query_compare.py`
- H20：`python3 rag/h20/h20_run.py`（需 8765）
- `/search`：文档 BM25×时间因子×实体因子，`score` 与 `rank` 单调；不再用段落最高分替换文档分。`/ask`：top-50 文档全部段落按文档因子重排。
- H2/H2b 不改 prompt、judge、doc/para 索引、JSONL；日期库 `~/search3_work/date_sidecar_v2/date.sqlite` 只读。
- 数据不在仓库内：doc 索引、段落库、HTML 均在 `~/search3_work/`，见 `../EVIDENCE.md`。

| 文件 | sha256 | 说明 |
|---|---|---|
| **副本边界** | — | **I4+P5 独立演示副本，含 /attachments、句级高亮、两段进度、PR 与页脚文案对齐；非 rag/current 交付基线，不得用于硬指标复现** |
| `server.py` | `7a83ba0a1b9897600b7e5b00b99cf7f480eeb9ed1ddafe4e32d7e4fa48782aea` | I4.1：在 H62 基线上新增 `/attachments`；2026-12-14 仅路径可移植性/离线启动修复；2026-12-19 前后端审计修复（`and_hits` 透传、GBK 附件/404 路径脱敏、/page 重定向白名单、缓存异常不落盘、解析容错、结构性引语与标题词法护栏、空内容重试）；2026-12-19 仅 `/search` 接入带冲突/降权豁免的 M3b 标题词覆盖提权（`weight=0.30`, `min_cov=0.60`, `min_terms=3`；payload 增 `title_cov_rerank`），`/ask` 与 `rag/current` 零改动；仅演示副本，非交付基线 |
| `entity_tree.json` | `1eec0e773da5106ee949c6f5c3809f248148a96499bfbac2e1a17ddeb40d71f2` | H24/H25 实体树；15 父单位 / 70 去重节点 / 103 词项 |
| `warmup_terms.txt` | `5f03a9f5aac1297d81cc3ddff603052d604d32a9f445b385135de09cd5721ef5` | H11.2 静态预热词表，164 行去重 |
| `static/index.html` | `33b443a748fa4dcae3d705a1960f26ffdef202ec1c74716181efdcbe5b62b309` | I4.2–I4.5 + P5 + 2026-12-19 前端 v2（双主题、双栏证据工作台、SVG 连线、遥测带、7:3 搜索侧栏、实体树抽屉、首页内嵌 5 组功能标签演示区/14 条去重样例、`unsupported_claim` 缺引用句提示、`v`/`gaoli` 等子域映射、关键词高亮；2026-12-19 晚二轮修复健康红点竞态与点击自愈、`mpacc` 保留、`dh` 子域、数字人文 2026-09 最新时效样例、未来年拒答与跨期快照口径）；非交付基线 |
| `run.sh` | `1ca5c414a4ac19d7e8aebd01fafa685e6b617547c51beb3e69306006cc6284b8` | H21 起服加 `-B`，不生成 `__pycache__`；检查三库；主模型与 judge 三变量均保护调用方覆盖；2026-12-14 缺 LLM key 仅告警并进入离线模式、不再 exit 2 |
| `eval.sh` | `2f8a53c1cc240c0aa34d0847ed172382a1971c0c23dc1451a8e96fd96c456b8b` | 转调 `rag/eval.sh`（→ `rag/g1/g1_eval.py`） |

## 口径说明

- G2 原指令写 `static/index.html` 取 **f0 版**；但 f0 版不含 F1 的“过期 badge”，会让 `demo.md` 第 3 条失效，因此当时改取 f1。H2a 增加发布日期 badge 与 `日期异常`；H2 兼容 `YYYY-MM`。
- H2 的 `relative`（今年/去年/前年）按 `years±1` 处理；无年份的 `current`（最新/目前）走 recency 规则：top-50 存在 ≥2024 的 valid 文档才罚 <2020。
- `2020年以前` 为 `historical_upper`，只降权 `year>2020`；`2020年以后/起` 为 `since`，只降权 `year<2020`；`suspect_future` 永不参与降权。
- 2027 在 sidecar 仅 2 条且均为 `suspect_future`；未来年护栏使其不重排。H2 不新增拒答逻辑，生成式拒答仍由 prompt/LLM 决定。
- H2b case 1：`f1b61943` / `dd8ce907`，`pub_date=2022-09-19`，标题“2023年”，`/ask` 与 `/search` 均列 1–2。

## 启动与复验

```bash
bash rag/current/run.sh                  # 默认 8765；需 doc/para/date 三库
RAG_SERVER=/path/to/server.py bash rag/current/run.sh --port 8767
~/search3_venv/bin/python rag/h2/h2_eval.py          # dev 门，不读 test
~/search3_venv/bin/python rag/h2/h2_time_cases.py    # 10 条时间专项
~/search3_venv/bin/python rag/h2/h2_verify_api.py    # 需 8765
~/search3_venv/bin/python rag/h2b/h2b_bench.py       # 20 查询×30 轮，需 8765
~/search3_venv/bin/python rag/h2b/h2b_summarize.py
~/search3_venv/bin/python rag/h5a/h5a_unit.py
~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5a/h5a_dev_eval.json
~/search3_venv/bin/python rag/h5a/h5a_time_cases.py
~/search3_venv/bin/python rag/h5a/h5a_f0_check.py
~/search3_venv/bin/python rag/h5b/h5b_unit.py
~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5b/h5b_dev_eval.json
~/search3_venv/bin/python rag/h5b/h5b_time_cases.py
~/search3_venv/bin/python rag/h5b/h5b_f0_check.py
~/search3_venv/bin/python rag/h5c/h5c_unit.py
~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5c/h5c_dev_eval.json
~/search3_venv/bin/python rag/h5c/h5c_time_cases.py
~/search3_venv/bin/python rag/h5c/h5c_f0_check.py
~/search3_venv/bin/python rag/h5d/h5d_unit.py
~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5d/h5d_dev_eval.json
~/search3_venv/bin/python rag/h5d/h5d_time_cases.py
~/search3_venv/bin/python rag/h5d/h5d_f0_check.py
~/search3_venv/bin/python rag/h5e/h5e_unit.py
~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5e/h5e_dev_eval.json
~/search3_venv/bin/python rag/h5e/h5e_time_cases.py
~/search3_venv/bin/python rag/h5e/h5e_f0_check.py
~/search3_venv/bin/python rag/h5f/h5f_unit.py
~/search3_venv/bin/python rag/h2/h2_eval.py --out rag/h5f/h5f_dev_eval.json
~/search3_venv/bin/python rag/h5f/h5f_time_cases.py
~/search3_venv/bin/python rag/h5f/h5f_f0_check.py
~/search3_venv/bin/python rag/h5g/h5g_top50.py --mode verify
~/search3_venv/bin/python rag/h5g/h5g_bench.py --port 8765 --rounds 30 --warmup 3
bash rag/current/eval.sh --skip-e2a --out-dir rag/h5g/h5g_eval_out
~/search3_venv/bin/python rag/h5h/h5h_unit.py
~/search3_venv/bin/python rag/h5h/h5h_api_check.py
powershell.exe -NoProfile -ExecutionPolicy Bypass -File rag/h5h/h5h_ui_check.ps1
~/search3_venv/bin/python rag/h5i/h5i_unit.py
~/search3_venv/bin/python rag/h5i/h5i_api_check.py
node rag/h5i/h5i_ui_400.js
~/search3_venv/bin/python rag/h5j/h5j_unit.py
~/search3_venv/bin/python rag/h7/h7_unit.py
~/search3_venv/bin/python rag/h7/h7_cases.py
~/search3_venv/bin/python rag/h7/h7_dev_eval.py
~/search3_venv/bin/python rag/h7/h7_time_cases.py
~/search3_venv/bin/python rag/h7/h7_f0_check.py
~/search3_venv/bin/python rag/h7_1/h7_1_unit.py
~/search3_venv/bin/python rag/h7_1/h7_1_cases.py
~/search3_venv/bin/python rag/h7_1/h7_1_dev_eval.py
~/search3_venv/bin/python rag/h7_1/h7_1_time_cases.py
~/search3_venv/bin/python rag/h7_1/h7_1_f0_check.py
~/search3_venv/bin/python rag/h7_2/h7_2_unit.py
~/search3_venv/bin/python rag/h7_2/h7_2_cases.py
~/search3_venv/bin/python rag/h7_2/h7_2_dev_eval.py
~/search3_venv/bin/python rag/h7_2/h7_2_time_cases.py
~/search3_venv/bin/python rag/h7_2/h7_2_f0_check.py
~/search3_venv/bin/python rag/h7_3/h7_3_unit.py
~/search3_venv/bin/python rag/h7_3/h7_3_cases.py
~/search3_venv/bin/python rag/h7_3/h7_3_dev_eval.py
~/search3_venv/bin/python rag/h7_3/h7_3_time_cases.py
~/search3_venv/bin/python rag/h7_3/h7_3_f0_check.py
~/search3_venv/bin/python rag/h9/h9_ab.py
~/search3_venv/bin/python rag/h9/h9_bench.py
bash rag/run.sh --port 8765              # 薄包装，等价 current/run.sh
~/search3_venv/bin/python rag/h13/h13_h7_3_checks.py
~/search3_venv/bin/python rag/h13/h13_demo8.py          # 需 8765/8766
~/search3_venv/bin/python rag/h13/h13_ask6.py           # 需 8765
~/search3_venv/bin/python rag/h14/h14_regress.py
~/search3_venv/bin/python -B rag/h25/h25_phrase.py
~/search3_venv/bin/python -B rag/h25/h25_eval.py
~/search3_venv/bin/python -B rag/h25/h25_time_cases.py
~/search3_venv/bin/python -B rag/h25/h25_f0_check.py
~/search3_venv/bin/python -B rag/h25/h25_demo.py          # 需 8765/8766
~/search3_venv/bin/python -B rag/h26/h26_probe.py          # 需 8765
~/search3_venv/bin/python -B rag/h26/h26_eval.py
~/search3_venv/bin/python -B rag/h26/h26_time_cases.py
~/search3_venv/bin/python -B rag/h26/h26_f0_check.py
~/search3_venv/bin/python -B rag/h26/h26_demo.py          # 需 8765/8766
~/search3_venv/bin/python -B rag/answer/h61_time.py       # 需 8765
~/search3_venv/bin/python -B rag/answer/h61_f0.py
~/search3_venv/bin/python -B rag/answer/h61_demo.py       # 需 8765/8766
```

注意：`bash rag/current/eval.sh` 默认仍会经 `g1_eval.py::e2a_level` 读取已冻结的 `queries_test.jsonl`；`--skip-e2a` 未给 `--out-dir` 时写 `rag/g1/eval_out_skip_e2a`，不覆盖 `g1/eval_out`。
