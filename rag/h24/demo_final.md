# H24 demo final

- run_at: `2026-11-26T20:01:48+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 11663.906 | answered | 8926.524 | 2737.382 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 28339.701 | answered | 11469.012 | 16870.689 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 8429.353 | answered | 5136.584 | 3292.769 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 31092.49 | answered | 14248.046 | 16844.444 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 3689.161 | refused | 1584.53 | 2104.631 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 2537.88 | refused | 2134.763 | 403.117 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 2583.191 | refused | 2893.868 | -310.677 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 508.629 | degraded | 2623.588 | -2114.959 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h24/h24_demo.py
```
