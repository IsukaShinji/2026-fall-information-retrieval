# v4 提交复核（2026-11-24）

- 结论：**全部通过**
- 机制：AND 阈值 10 -> 30；run1 冻结，run2 新导出。
- 交付目录：`rag/run2_and30/build`（不打包 zip；两份 xlsx 直接放文件夹）
- run1 SHA-256 `a6941c79018601a28b3755971633e090263e6907b8df9257500041e4edf9a33a`（与冻结件一致：True）
- run2 SHA-256 `9a48c4e12a5b1b318bb1e36767fd6406bd5ea4943426fb9b171f9344ff9a4e52`

| 检查 | 结果 |
| --- | --- |
| A_header | True |
| A_ids | True |
| A_groups | True |
| A_queries | True |
| A_content | True |
| A_dedupe | True |
| B_header | True |
| B_ids | True |
| B_groups | True |
| B_queries | True |
| B_content | True |
| B_dedupe | True |
| run1_frozen_hash | True |
| folder_files | True |
| temp_url_membership | True |

| run | rows | queries | empty | >32000 | sanitized mismatch | replacement chars | sha1 dups | near-dup pairs | URLs missing |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 1680 | 168 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| B | 1680 | 168 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
