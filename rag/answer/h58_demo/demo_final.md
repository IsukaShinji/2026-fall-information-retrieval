# H6 demo final

- run_at: `2026-11-28T21:28:13+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `FAIL`; all_terminal `true`; all_expected `false`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 8281.239 | answered | 8926.524 | -645.285 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 13059.198 | answered | 11469.012 | 1590.186 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 3983.232 | answered | 5136.584 | -1153.352 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 25350.9 | answered | 14248.046 | 11102.854 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 785.955 | refused | 1584.53 | -798.575 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 716.984 | refused | 2134.763 | -1417.779 |
| 7 | dev-004 | 8765 | answered | None | 5 | 2026-03-18 | 6059.184 | refused | 2893.868 | 3165.316 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 296.363 | degraded | 2623.588 | -2327.225 |

## Status comparison

- `dev-004`: G2 `refused/generator_insufficient` -> H6 `answered/None`; explanation pending.

## Reproduction

```bash
~/search3_venv/bin/python rag/h6/h6_demo_run.py
```
