# I4.3 两段式真实进度
- 结论：通过；先请求 `/search?top=10` 并立即显示候选数与真实毫秒，再请求 `/ask`；未使用伪造阶段名。
- `dev-003`：首屏 `445.227 ms`，10 条候选，终态 answered `4376.884 ms`。
- `dev-004`：首屏 `412.088 ms`，10 条候选，终态 answered `4844.600 ms`。
- `dev-006`：首屏 `154.998 ms`，10 条候选，终态 answered `3749.382 ms`。
- 验收方式：Node 直接执行副本页面的 `runAsk`/`requestJson`，真实 fetch 8767；3/3 ≤1 s。
- 复跑：`node rag/answer/i4_3_progress_check.js`
