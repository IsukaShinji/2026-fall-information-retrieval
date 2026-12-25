# H13 demo final

- run_at: `2026-11-25T22:24:55+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 7559.338 | answered | 8926.524 | -1367.186 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 22758.481 | answered | 11469.012 | 11289.469 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 4978.727 | answered | 5136.584 | -157.857 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 16446.326 | answered | 14248.046 | 2198.28 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1076.98 | refused | 1584.53 | -507.55 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1761.044 | refused | 2134.763 | -373.719 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1760.413 | refused | 2893.868 | -1133.455 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 276.11 | degraded | 2623.588 | -2347.478 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h13/h13_demo8.py
```
