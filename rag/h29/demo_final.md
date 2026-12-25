# H29 demo final

- run_at: `2026-11-26T21:15:06+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 7149.808 | answered | 8926.524 | -1776.716 |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 15918.968 | answered | 11469.012 | 4449.956 |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 5861.05 | answered | 5136.584 | 724.466 |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 13344.071 | answered | 14248.046 | -903.975 |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1761.557 | refused | 1584.53 | 177.027 |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1576.577 | refused | 2134.763 | -558.186 |
| 7 | dev-004 | 8765 | refused | generator_insufficient | 5 | 2026-03-18 | 1864.174 | refused | 2893.868 | -1029.694 |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 466.959 | degraded | 2623.588 | -2156.629 |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/h29/h29_demo.py
```
