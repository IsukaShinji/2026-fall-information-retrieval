# H17 来源链接在线优先 + 本地存档回退

结论：`/page` 先 HEAD 探测，失败回 `/archive`；dev-001 的 5 条引用 4 条落存档、1 条回原站；检索/答案未变。
- 分支：art 404 ×2 → `/archive`；www1 证书过期（CERTIFICATE_VERIFY_FAILED）×2 → `/archive`；cmst 200 ×1 → 302 原 URL。
- 存档页：三篇均 200，含“原站不可用，以下是本地存档”、标题、原 URL、发布日期、正文；4831/13240/13799 B，4/14/12 段。
- 探测：HEAD 2s、跟随重定向、verify=True；按 URL 缓存 600s（LRU 2000）；首次 35/15/33 ms，二次命中缓存。
- 实现：`search3_venv` 无 `requests`，用 `urllib.request` 等价实现；默认 opener 遵循环境代理，故 www1 立即报证书过期。
- 回归：`/search` dev-001 top-10 的 rank/sha1/score 与 F0 逐项一致（250 ms）；`/ask` dev-001 仍 answered、5 条 citations、3 claims、首条为 art。
- 前端：来源卡标题改指 `/page?sha1=&url=`，右下“本地存档”直链 `/archive?sha1=`；答案区/引用编号未动。
- 红线：未改检索/生成/时间/实体/prompt/judge/索引/sidecar；未读 test；日志无 key。逐条证据见 `h17_links.json`。
- 复现：`bash rag/current/run.sh --port 8765`；`curl -s -o /dev/null -w '%{http_code} %{redirect_url}\n' 'http://127.0.0.1:8765/page?sha1=01ac9e54030043d3d56ab9ef8685b70383fa01d5&url=http%3A%2F%2Fart.ruc.edu.cn%2Finfo%2F1020%2F1190.htm'`；`curl -s 'http://127.0.0.1:8765/archive?sha1=01ac9e54030043d3d56ab9ef8685b70383fa01d5' | grep -c '原站不可用，以下是本地存档'`。
