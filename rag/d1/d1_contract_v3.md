# D1.2b /ask 契约 v3

- `GET /ask?q=...`；q 为空/空白/超过 512 字符 → 400；未知路径 → 404。
- 顶层状态：`answered | refused | degraded`；200 响应均带 `reason`（answered 为 `null`）。
- `answered`：生成答案通过逐 claim/逐引用校验；`answer` 非空，citations 保留 top-5，`reason=null`。
- `refused`：`answer=null`，保留 citations；`reason ∈ generator_insufficient | no_citation | invalid_citation | unsupported_claim`。
- claim 按 `。！？；` 切分；每个 `[n]` 为一个 citation pair；同一 claim 内重复编号只判一次。模型把 `[n]` 放到下一句句首或输出为独立片段时，归并到前一句；归并后仍无引用的 claim 直接记 unsupported，不送 judge。
- 词项守卫：claim 去掉引用标记后，用 jieba 切词；至少一个长度 ≥2 的非停用词必须逐字出现在被引段落正文中；否则该 pair 记 `unrelated`，不送 judge。
- 批量 judge：所有通过词项守卫的 pair 一次调用；独立 prompt、temperature=0；每个 pair 输出 `support | partial | contradict | unrelated`。
- judge 模型：`RAG_LLM_JUDGE_MODEL` 设置则使用它；未设置则使用生成模型并记 `self_judge=true`。
- 支持规则：仅 `support` 计入 `citation_support_rate`；claim 至少一条 `support` 且无 `contradict` 才算 supported；任一 claim unsupported → `refused/unsupported_claim`。
- `citation_support_rate = support pair 数 / 全部被引 pair 数`；`partial`、`contradict`、`unrelated` 均不计支持。
- judge 超时、HTTP 失败、空输出、JSON 不合法、缺少任一预期 pair → `degraded/verification_unavailable`，answer=null，保留 citations 与已取得的 verification。
- HTTP 上游错误仍按 D1.2a：200 `degraded`，`reason=model_unavailable | timeout | parse_error | http_<code>`；配置缺失 503，检索失败 503。
- 响应新增：`generation_ms`、`judge_ms`、`model`、`judge_model`、`self_judge`、`verification`；`verification` 含 claims、decisions、citation_support_rate、unsupported_claim_ids、judged_pair_count。
- 日志：status、reason、generation_ms、judge_ms、citation_support_rate、model/judge_model；不记录 key、Authorization、Bearer、prompt 或生成全文。
- 本阶段不改检索、评分、证据选择、索引、原始数据；不做 E 板块评测。
