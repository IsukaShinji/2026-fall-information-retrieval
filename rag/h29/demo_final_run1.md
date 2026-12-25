# H29 demo final

- run_at: `2026-11-26T21:14:09+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `FAIL`; all_terminal `true`; all_expected `false`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 8964.075 | answered | 8926.524 | 37.551 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 22491.197 | answered | 11469.012 | 11022.185 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 4928.059 | answered | 5136.584 | -208.525 |
| 4 | test-010 | 8765 | degraded | verification_unavailable | 5 | 2013-06-05 | 34687.276 | answered | 14248.046 | 20439.23 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 2267.279 | refused | 1584.53 | 682.749 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1892.199 | refused | 2134.763 | -242.564 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1742.852 | refused | 2893.868 | -1151.016 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 504.369 | degraded | 2623.588 | -2119.219 |

## Status comparison

- `test-010`: G2 `answered/None` -> H6 `degraded/verification_unavailable`; explanation pending.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h29/h29_demo.py
```
