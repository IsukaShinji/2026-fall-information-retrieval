# H48：来源卡按“答案引用/未引用”分区

## 结论

- 只改前端：`answered` 态按答案文本中出现的 `[n]` 分区；已引用卡按编号正常展示，未引用卡收进“另有 N 条检索结果”折叠组。
- `/ask` 响应结构、后端、排序、答案、prompt、judge、索引均未改；server 哈希仍 `c09308d1…`。
- 拒答/降级路径仍调用原平铺 `renderSources`，证据列表不变。

## 实现

- `renderSources` 新增可选 `citedNums`：传入 Set 时分区，不传时保持旧平铺行为。
- `showAnswered` 从 `data.answer` 提取 `Set<number>` 后传入；引用卡与折叠卡均保留原 `source-N` id、日期、摘录、存档链接。
- 折叠行使用与来源卡一致的 `1px solid var(--line)` 边框、白色背景、14px 圆角与箭头 `▸/▾`，未新增颜色。
- 空组规则：全引用时不生成折叠组；全未引用时 0 张外露卡、N 张全部在折叠组。
- 折叠组默认 `hidden`，按钮维护 `aria-expanded`；展开后卡片完整可见。

## 验证

- 前端 DOM 单测 `rag/answer/h48_render_check.js`：`pass=true`。
  - 引用 {1,2}：外露 2 张、折叠 3 张、标题“另有 3 条检索结果”，展开/收起箭头正确。
  - 引用 {1..5}：外露 5 张、无折叠组。
  - 引用空集：外露 0 张、折叠 5 张。
  - 不传 `citedNums`（拒答路径）：平铺 5 张、无折叠组。
- 真实 dev-001：`answered`、citations `5`；答案实际引用编号 `[1]`（连续 3 次一致），因此 **1 在上、2–5 折叠**。验收文案中的“1、2 在上”取决于生成答案是否出现 `[2]`；当前生成器未引用 2，前端逻辑会在出现 2 时自动保留。
- 真实 test-007：`answered`、citations `5`；答案实际引用 `[1]`，因此 1 在上、2–5 折叠；若未来 5 条全被引用，DOM 单测已覆盖“不折叠”。
- 真实拒答 dev-019：`refused`、reason `generator_insufficient`、citations `5`；拒答路径仍平铺。
- `node --check` 抽出的页面脚本通过；页面仅 1 个 `<script>`、1 个 `</html>`，标签完整。

## 哈希

- `rag/current/static/index.html`：`89951207…` → `6529aae8…`。
- `rag/current/SHA256SUMS`：7/7 OK；仅 `static/index.html` 一项变化。
- 运行副本 `~/search3_work/rag/app/static/index.html` 已同步为同一哈希。

## 证据与复跑

- 报告：`rag/answer/h48_report.md`；DOM 检查：`node rag/answer/h48_render_check.js`。
- 真实响应：`rag/answer/h48_dev001_live.json`、`h48_test007_live.json`、`h48_refused_live.json`。
- 哈希：`cd rag/current && sha256sum -c SHA256SUMS`。
