# H26 demo final

- run_at: `2026-11-26T20:36:04+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 7143.752 | answered | 8926.524 | -1782.772 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 52606.728 | answered | 11469.012 | 41137.716 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 3977.294 | answered | 5136.584 | -1159.29 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 56088.225 | answered | 14248.046 | 41840.179 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1143.746 | refused | 1584.53 | -440.784 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 2105.022 | refused | 2134.763 | -29.741 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1854.306 | refused | 2893.868 | -1039.562 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 485.005 | degraded | 2623.588 | -2138.583 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h26/h26_demo.py
```
