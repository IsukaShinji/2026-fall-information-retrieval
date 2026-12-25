# D1.2a /ask 契约 v2

- `GET /ask?q=...`；q 为空/空白/超过 512 字符 → 400；未知路径 → 404。
- 顶层状态只能是 `answered | refused | degraded`；三种 200 响应都带 `reason` 字段（answered 为 `null`）。
- `answered`：`answer` 非空；至少一个 `[n]`；所有 `n` 均在 `1..evidence_count`；`citations` 保留 top-5。
- `refused`：`answer=null`，保留 top-5 evidence（若检索为空则 citations 为空）；`reason ∈ generator_insufficient | no_citation | invalid_citation`。
- `generator_insufficient`：模型明确 insufficient、空答案、空内容或 `answered` 但 answer 为空。
- `no_citation`：有答案但没有任何 `[n]`。
- `invalid_citation`：存在 `[n]`，但任一 `n < 1` 或 `n > evidence_count`。
- `degraded`：只表示模型侧网络/HTTP/JSON/解析失败；`answer=null`，保留 top-5 evidence；`reason ∈ model_unavailable | timeout | parse_error | http_<code>`。
- HTTP 上游错误（如 401/403/404/429/5xx）统一返回 200 `degraded`，`reason=http_<实际状态码>`；5xx 最多重试 1 次。配置缺失仍返回 503 `llm_not_configured`；检索失败仍返回 503 `retrieval_failed`。
- 检索：doc top-50 → `para` 表 → V2 answer-type 0.15 + cap=2 → top-5；本阶段不改检索、评分和证据选择。
- LLM：stdlib `urllib.request`；`POST base_url.rstrip('/') + '/chat/completions'`；Bearer key 只从环境变量读取；timeout=30；temperature=0。
- 日志：status、reason、耗时、错误类型、model；不记录 key、Authorization、Bearer、prompt 或生成全文。
- 本阶段不做逐句支持校验、批量 LLM 裁判或严格拒答；这些属于 D1.2b。
