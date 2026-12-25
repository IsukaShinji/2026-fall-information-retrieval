# H54：OR 退化提示、无日期不猜年份、拒答记忆

- 结论：通过；仅修改 `rag/current/static/index.html`，server/检索/排序/prompt/judge/索引未动。
- OR：`/search` 响应 `semantics==='OR'` 时，结果区首行显示灰字“全词未命中，当前按部分词匹配展示，结果可能较宽泛。”，结果数组与排序不变。
- 注：OR 提示依赖 H55 的 `semantics` 字段。
- 日期：删除 `maxYear` 回退；仅 `validity==='valid'` 且 `pub_date` 合法时显示年份与 `N 年前`；`none`/`suspect_future` 统一灰标“时间未知”，不显示过期提示。
- 验收断言：valid 2021 → `2021 年` + `信息为 5 年前，可能已过期`；valid 2025 → `1 年前`；none/suspect_future → `时间未知` 且 stale 为 `null`；OR 首行 class `or-note`。
- 拒答：`showRefused(data, query)` 记录 `lastRefusedQuery`；“改用搜索”优先使用该值，输入框清空后仍搜原问题。
- tab：`degradedResultsActive` 标记降级结果；切换模式时清空 `resultsList` 并隐藏 `resultsPanel`，不残留上一轮降级卡。
- 回归边界：server `bf2bc36b…` 未变；H51 dev `14/17`、H52 demo `8/8` 的接口口径不受前端改动影响；index `1faf72a2…`。
- 复跑：`sed -n '/<script>/,/<\\/script>/p' rag/current/static/index.html | sed '1d;$d' | node --check`（语法）；浏览器手动验 dev-001、无日期卡、OR query、拒答转搜索。
