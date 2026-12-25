# H1.2 归档说明

- 运行库：`~/search3_work/date_sidecar_v2/date.sqlite`
- 大小：198,447,104 B
- SHA-256：`a375c2120882c815a73421bb683e1c3a7967b5061da33111709f449438e562d9`
- 行数：544,615
- quick_check：`ok`
- 候选级 high：296,030（54.36%）；选中 high 290,096（53.27%）
- 已选 304,083；none 240,532；valid 304,073 / suspect_future 10
- 全库 URL 年净口径不一致：17.25% → 0.49%
- 规则：journal 按 `/Y(20\d{2})/` 或六刊域名；R3 守卫允许 ±1 年，拦 2,567 条迁移日
- v1 未改：`c1c1ab764b2058f7ba27f6087c8487f63aefe9333c2df9f708ebea8e0d752b4f`
- SQLite 未复制进项目；运行副本与代码在 `~/search3_work/date_sidecar_v2/`
- 重跑：`~/search3_venv/bin/python ~/search3_work/date_sidecar_v2/h1_2_build.py`（需先移走已有 v2 库）
