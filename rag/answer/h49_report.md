# H49：同一文档多段标注

## 结论

- 只改前端：来源卡与搜索结果按 `sha1（缺失时 url）` 判重，每个键第一次出现不标，第二次及以后在日期 badge 同排加“同一文档另一段”。
- 问答与搜索复用同一判重助手；后端、排序、答案、prompt、judge、索引均未改，server 哈希仍 `c09308d1…`。

## 实现

- 新增 `docIdentity(item)`：优先 `item.sha1`，缺失时回退 `item.url`。
- 新增 `duplicateDocIds(items, idOf)`：按传入顺序记录首次键，返回重复项 id 集合。
- `renderSources` 先按 citation 编号排序计算重复编号，再分组渲染；保证 `[1]` 先于 `[2]`、`[3]` 先于 `[4]`。
- `renderResults` 按结果 rank 顺序计算重复 rank，同一逻辑直接复用。
- 样式 `.same-doc`：12px、灰色 `var(--muted)`、`1px solid var(--line)`、999px 圆角、白底，与年份 badge 同排，无新增颜色。

## 验证

- DOM 单测 `rag/answer/h49_render_check.js`：`pass=true`。
  - 平铺 5 条、两组重复：标注序列 `[0,1,0,1,0]`，即 `[2][4]` 有标注。
  - H48 折叠分组下：标注序列仍 `[0,1,0,1,0]`，展开后 `[2][4]` 有标注。
  - 搜索 rank 判重：重复 rank 集合 `[2,4]`。
  - 五条 sha1 全不同：标注 `[0,0,0,0,0]`，零标注。
- dev-001 实际 citations：`[(1, '01ac9e54030043d3d56ab9ef8685b70383fa01d5'), (2, '01ac9e54030043d3d56ab9ef8685b70383fa01d5'), (3, '387bf6d03225f0a1f44efc00d7c040977a0e12ca'), (4, '387bf6d03225f0a1f44efc00d7c040977a0e12ca'), (5, 'e2501a34072a017b4e7889afa1e9b30d5843d229')]`；`[1][2]` 同 sha1、`[3][4]` 同 sha1，故 `[2][4]` 标注、`[1][3]` 不标。
- 拒答态 dev-019：`[(1, '51f4a754b63a86c338da96eac8a9fe02d9e65b5b'), (2, '9b09a19568f0cbdcf69dd0d17b0c201ed0266f8a'), (3, '51f4a754b63a86c338da96eac8a9fe02d9e65b5b'), (4, '5cd93aa2d003f7788b63401427638775074efbef'), (5, '141913737351a7dbcc5694b91e9b250e85de9e18')]`；`[1][3]` 同 sha1，平铺时 `[3]` 标注、`[1]` 不标，其余不标。
- `/ask` 与 `/search` 响应结构未改；仅页面展示增加一个 meta span。

## 哈希

- `rag/current/static/index.html`：`6529aae8…` → `f2e1246d…`。
- `rag/current/SHA256SUMS`：7/7 OK；仅 `static/index.html` 一项变化。
- 运行副本 `~/search3_work/rag/app/static/index.html` 已同步为同一哈希。

## 证据与复跑

- 报告：`rag/answer/h49_report.md`；DOM 检查：`node rag/answer/h49_render_check.js`。
- 真实响应：`rag/answer/h48_dev001_live.json`、`rag/answer/h48_refused_live.json`。
- 哈希：`cd rag/current && sha256sum -c SHA256SUMS`。
