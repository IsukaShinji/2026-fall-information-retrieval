# H47-A 报告：问答态短 query 软提示

结论：问答模式下，非疑问短句会在输入框下方显示灰字提示；不阻止发送，切换搜索或输入变完整后自动消失。只改前端。

规则：去空格后含中英文/数字、不含 `？?吗呢怎么如何什么哪谁几`、且不超过 12 字时显示。任务原文写 `<8 字`，但 10 字的验收样例“东方女子学堂招生简章”要求显示，二者冲突；以验收样例为准取上限 12 字。`!!!` 因无有效字符不显示。

验收模拟（问答模式）：`东方女子学堂招生简章` → 显示；完整问句 → 不显示；`!!!` → 不显示；`东方女子学堂招生简章？` → 不显示；切到搜索 → 不显示。提示文案与任务一致。

实现：`rag/current/static/index.html` 增加 `#shortAskHint`、`input` 监听、`setMode` 与初始 URL 查询后的刷新；未改后端、检索、prompt、judge、索引。

校验：内联脚本 `node --check` 通过；静态断言 5/5；短时起服 `/health` 200，首页返回 `#shortAskHint`；随后已停服，`/ask` 与 `/search` 请求逻辑未改。

哈希：`static/index.html` `31ece41c…` → `89951207…`；`rag/current/SHA256SUMS` 仅重算该 1 项，清单 7/7；项目副本与 `~/search3_work/rag/app/static/index.html` 双份一致。

复验：`(cd rag/current && sha256sum -c SHA256SUMS)`；`awk '/<script>/{f=1;next}/<\\/script>/{f=0}f' rag/current/static/index.html | node --check`。
