# H34 demo final

- run_at: `2026-11-26T22:18:26+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 6978.025 | answered | 8926.524 | -1948.499 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 16322.312 | answered | 11469.012 | 4853.3 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 5599.081 | answered | 5136.584 | 462.497 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 31529.742 | answered | 14248.046 | 17281.696 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1775.831 | refused | 1584.53 | 191.301 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1645.242 | refused | 2134.763 | -489.521 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1194.092 | refused | 2893.868 | -1699.776 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 255.88 | degraded | 2623.588 | -2367.708 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h34/h34_demo.py
```
