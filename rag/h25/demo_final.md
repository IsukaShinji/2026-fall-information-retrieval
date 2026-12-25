# H25 demo final

- run_at: `2026-11-26T20:16:39+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 7403.769 | answered | 8926.524 | -1522.755 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 24662.497 | answered | 11469.012 | 13193.485 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 6288.027 | answered | 5136.584 | 1151.443 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 35747.957 | answered | 14248.046 | 21499.911 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 2330.125 | refused | 1584.53 | 745.595 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 2203.364 | refused | 2134.763 | 68.601 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1758.854 | refused | 2893.868 | -1135.014 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 496.943 | degraded | 2623.588 | -2126.645 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h25/h25_demo.py
```
