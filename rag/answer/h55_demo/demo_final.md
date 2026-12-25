# H6 demo final

- run_at: `2026-11-28T20:46:32+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 7607.61 | answered | 8926.524 | -1318.914 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 8946.065 | answered | 11469.012 | -2522.947 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 2756.921 | answered | 5136.584 | -2379.663 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 21311.285 | answered | 14248.046 | 7063.239 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1850.468 | refused | 1584.53 | 265.938 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1241.232 | refused | 2134.763 | -893.531 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1414.325 | refused | 2893.868 | -1479.543 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 284.015 | degraded | 2623.588 | -2339.573 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python rag/h6/h6_demo_run.py
```
