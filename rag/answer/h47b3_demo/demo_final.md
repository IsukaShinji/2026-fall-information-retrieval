# H6 demo final

- run_at: `2026-11-28T12:18:22+0800`
- warmup: `3` rounds x `0` `/search` queries; requests `0`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8775 | answered | None | 5 | None | 5178.444 | answered | 8926.524 | -3748.08 |
| 2 | dev-018 | 8775 | answered | None | 5 | None | 12577.057 | answered | 11469.012 | 1108.045 |
| 3 | test-007 | 8775 | answered | None | 5 | 2021-09-06 | 3896.668 | answered | 5136.584 | -1239.916 |
| 4 | test-010 | 8775 | answered | None | 5 | 2013-06-05 | 19532.867 | answered | 14248.046 | 5284.821 |
| 5 | dev-019 | 8775 | refused | generator_insufficient | 5 | None | 2113.798 | refused | 1584.53 | 529.268 |
| 6 | dev-024 | 8775 | refused | generator_insufficient | 5 | 2025-04-17 | 1849.743 | refused | 2134.763 | -285.02 |
| 7 | dev-004 | 8775 | refused | generator_insufficient | 5 | 2026-03-18 | 1982.856 | refused | 2893.868 | -911.012 |
| 8 | dev-001 | 8776 | degraded | model_unavailable | 5 | None | 603.801 | degraded | 2623.588 | -2019.787 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python rag/h6/h6_demo_run.py
```
