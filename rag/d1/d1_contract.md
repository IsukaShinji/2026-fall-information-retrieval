# D1.1 /ask 契约

- `GET /ask?q=...`；q 为空/空白/超过 512 字符 → 400；未知路径 → 404。
- 200 `answered`：`{query,status,answer,citations,evidence_count,took_ms,model}`；`citations[].n` 为 1..5。
- 200 `degraded`：`status=degraded`、`answer=null`、返回 top-5 evidence；不阻断 `/search`。
- 错误：`{error:{code,message}}`；`retrieval_failed`/`llm_not_configured` → 503；`auth_error`/`endpoint_model`/`rate_limit` → 502。
- 检索：doc top-50 → `para` 表 → V2 answer-type 0.15 + cap=2 → top-5；不读 HTML。
- LLM：stdlib `urllib.request`；`POST base_url.rstrip('/') + '/chat/completions'`；Bearer key 只从环境变量读取；timeout=30；temperature=0。
- 重试/映射：5xx、URLError、timeout 重试 1 次；401/403=`auth_error`；404=`endpoint_model`；429=`rate_limit`；其余失败 degraded。
- 日志：status、耗时、错误类型、model；不记录 key、Authorization、prompt 或生成全文。
