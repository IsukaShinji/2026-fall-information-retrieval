# H18 信任边界、搜索接入、无正文回退与 HEAD 误判

结论：`/page` 只信 sha1 并只探测 ruc.edu.cn；搜索/降级卡接入存档；无正文与 405 站点均按预期处理；排序/答案未变。
- `/page?url=https://example.com` → 400；缺 sha1/非法 sha1 均 400；未知 sha1 → 404。
- art sha1 → 302 `/archive`（url 参数被忽略，不参与跳转）；cmst sha1 → 302 原站；无头 Edge 搜索卡标题与“本地存档”均命中同一 sha1。
- 白名单：`ruc.edu.cn`/`*.ruc.edu.cn` 才探测；example.com、evilruc.edu.cn、ruc.edu.cn.evil.com 均拒绝；非校内不发外部请求。
- 无正文：para 无行的 `c3d81c82…` 回退 doc，200 HTML（1365 B），标题“清史国际”，含“该页原站无可提取正文”。
- HEAD：405/501 回退一次 GET（2s，只读状态码）；本地 405→200 判在线、405→404 判离线；在线 TTL 600s、离线 60s。
- 回归：dev doc17 `14/17`、MRR `0.5343`、hit_all `11/17`；时间专项 `10/10`；F0 `4/4`（dev-001/006/008/024）。
- 版本 `h17-20261125`；server `0eb9227b…`、index `c4b78368…`；未改排序/答案/时间/实体/prompt/judge/索引/sidecar，未读 test。
- 复现：`~/search3_venv/bin/python rag/h18/h18_probe_test.py`；`~/search3_venv/bin/python rag/h18/h18_regress.py`；`python3 rag/h18/h18_http_check.py`。
- 证据：`h18_links.json`、`h18_probe_test.json`、`h18_regress.json`、`h18_ui.json`；全仓清单见 `rag/h18/SHA256SUMS`。
