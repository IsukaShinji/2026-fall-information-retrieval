# W4 状态与交付验收（2026-12-13）

## 1. 本体与展示进度
- 主项目提交 616fef6（跨厂商 900 条校准 + Carbon P0/P1 已合入；75 份 SHA256SUMS 647/647 OK）。
- 期末展示/期末展示_增强校园搜索引擎_5页.pptx 仍待最后按定稿讲稿重构。

## 2. work4 完成状态（学号 IsukaShinji，350 条）
- W4.1/W4.2：rows.jsonl（350）、fetched_pages.jsonl（L1=316 含 exact 286/norm 30，L2=8，L3=26 不可达判 0）。
- W4.3：votes.jsonl（350 条，0 错，needs_human=0）。S1 claude-opus-5-5 324/324，S2 gpt-6-luna 324/324，S3 gpt-6.3-astra 109/109。
- W4.4：已生成 work4/IsukaShinji.xlsx 与 work4/review_report.md（总 0 分 136/350=38.86%，分布 0=136/1=94/2=31/3=49/4=40，|极差|>=2 高分歧 20 条）。
- 验收：main.py 同路径读取 350 行硬门全过；隐私扫描 0 命中；无 .tmp/__pycache__；git status 仅 ?? work4/。

## 3. 记录与口径（2026-12-13 补记，不改变任何分数）
- 三票模型与计划不同：实际 S1 `claude-opus-5-5`、S2 `gpt-6-luna`、S3 `gpt-6.3-astra`；原计划为 `claude-sonnet-5-5` / `gpt-6.3-astra` / `gemini-4-hydrogen`。实际为 1 家 Claude + 2 家 OpenAI，投票独立性下降，中位数结论不变但需如实记录。
- 26 条判 0 的依据：`news1.ruc.edu.cn` 证书已过期（实测 `SEC_E_CERT_EXPIRED`），带浏览器 UA 直连仍返回 403；其中 24 条 `tls_error`、2 条 `http_502`。另有 23 条在 `manifest_full_544615.csv` 存在 `www1.ruc.edu.cn` 同路径镜像且本地 HTML 可取，但按 `README` 注 2“打不开标 0”与同 pair 双人标注一致性，维持 0，不做内容式补分。
- 0 分占比 38.86% 的归因：129 条大创题中 3 分 41 + 4 分 37 = 78/129，均为带截止时间的真实申报通知，按题目给的第 3 条显式规则应得 3–4；全表 4 分共 40（大创 37 + 室外体育场地 3）。属 query 组成所致，不压制分布。
- 交付表 `IsukaShinji.xlsx` 零改动，未重跑 `w4_build.py`；20 条高分歧维持中位数，不做手工微调。
