# H62 demo final

- run_at: `2026-11-29T09:07:40+0800`
- warmup: `3` rounds x `7` `/search` queries; requests `21`; ok `true`
- verdict: `PASS`; all_terminal `true`; all_expected `true`

| # | qid | port | status | reason | citations | first_pub_date | took_ms | G2 status | G2 took_ms | delta_ms |
|---:|---|---:|---|---|---:|---|---:|---|---:|---:|
| 1 | dev-001 | 8765 | answered | None | 5 | None | 4363.171 | answered | None | None |
| 2 | dev-018 | 8765 | answered | None | 5 | None | 15575.548 | answered | None | None |
| 3 | test-007 | 8765 | answered | None | 5 | 2021-09-06 | 2929.159 | answered | None | None |
| 4 | test-010 | 8765 | answered | None | 5 | 2013-06-05 | 11131.359 | answered | None | None |
| 5 | dev-019 | 8765 | refused | generator_insufficient | 5 | None | 1271.589 | refused | None | None |
| 6 | dev-024 | 8765 | refused | generator_insufficient | 5 | 2025-04-17 | 1084.952 | refused | None | None |
| 7 | dev-004 | 8765 | answered | None | 5 | 2026-03-18 | 4102.04 | answered | None | None |
| 8 | dev-001 | 8766 | degraded | model_unavailable | 5 | None | 421.029 | degraded | None | None |

## Status comparison

- `8/8` statuses match G2; no status difference.

## Reproduction

```bash
~/search3_venv/bin/python -B rag/answer/h62_demo.py
```
