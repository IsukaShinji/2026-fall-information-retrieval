#!/usr/bin/env python3
"""第九轮入队：把"手里有 URL 但当时没拿到内容"的重新挂回 pending。

两类：
  A. failed 且 http_code 不是 404（404 是硬失败，重试纯浪费）—— 503/超时/DNS/403/500/502
     在校园网稳定后很可能是暂时的；
  B. 成功页为 0 的主机的全部 URL（这些站当初多半整站失败）。
只改状态，不删任何行。
"""
import sys
from pathlib import Path
ROOT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "工具"))
import campus_dns  # noqa: F401
from crawler.store import Store

st = Store(autocommit_pages=200, autocommit_seconds=2.0)
st.recover()
with st._lock:
    st._begin()
    a = st._conn.execute(
        "UPDATE url SET state='pending', attempts=0, next_try_ts=0, redirect_to=NULL"
        " WHERE state='failed' AND (http_code IS NULL OR http_code<>404)").rowcount
    b = st._conn.execute(
        "UPDATE url SET state='pending', attempts=0, next_try_ts=0, redirect_to=NULL"
        " WHERE state IN ('failed','skipped','redirect') AND host IN ("
        "   SELECT host FROM url GROUP BY host HAVING SUM(state='done')=0)").rowcount
    c = st._conn.execute(
        "UPDATE url SET state='pending', attempts=0, next_try_ts=0, redirect_to=NULL WHERE state='pending' AND attempts>0"
    ).rowcount
st.commit()
print(f"入队：A 可重试失败 {a} 条，B 零成功 host {b} 条，C 顽固 pending 归零 {c} 条")
print("当前 pending =", st.count_pending())
st.close()
