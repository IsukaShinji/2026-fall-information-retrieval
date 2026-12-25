"""把"注册时因深度/长度/参数上限被永久标成 skipped"的 URL 放回待抓队列。

背景（笔记 §41）：`_nofollow_reason` 在**注册 URL 那一刻**判定深度，一旦某 URL 第一次
是从深链条（如"下一篇"链）发现的，就被标成 skipped；之后即使有浅层页面也链接到它，
`ensure_urls` 看到"已存在"就跳过，不会救回来。实测这批 URL 里绝大多数是**真内容页**。

用法：
    python3 工具/rescue_depth.py            # 只报告，不改库
    python3 工具/rescue_depth.py --apply    # 真正把它们置回 pending

安全：只改 `url.state`（skipped → pending）和 `note`，不删任何行、不动 page/link 等表。
"""
from __future__ import annotations

import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB = ROOT / "crawler" / "data" / "crawl.sqlite"


def main() -> int:
    apply = "--apply" in sys.argv
    if "--unjunk-lexeme" in sys.argv:
        # §41.8：`showArticleByLexeme.do?articleID=N`（N 非空）是真正的论文页，
        # 被过宽的 junk 规则误挡。注意**不能用 SQL 的 LIKE 判空**：
        # `canon LIKE '%articleID='` 对空值和非空值都成立，必须在 Python 里解析参数。
        conn = sqlite3.connect(f"file:{DB}?mode={'rw' if apply else 'ro'}", uri=True)
        rows = conn.execute("SELECT id, canon FROM url WHERE state='skipped'"
                            " AND note='junk_url' AND canon LIKE '%showArticleByLexeme%'").fetchall()

        def aid_of(u: str) -> str:
            for kv in u.partition("?")[2].split("&"):
                k, _, v = kv.partition("=")
                if k == "articleID":
                    return v
            return ""

        ids = [i for i, u in rows if aid_of(u)]
        print(f"journal 文章页待放行 {len(ids)} 条（另 {len(rows)-len(ids)} 条是真空壳，继续挡）")
        if not apply:
            print("（只报告。加 --apply 才会改库）")
            return 0
        conn.executemany("UPDATE url SET state='pending', next_try_ts=0, note='rescued:lexeme'"
                         " WHERE id=?", ((i,) for i in ids))
        conn.commit()
        print("已置回 pending；当前 pending 合计",
              conn.execute("SELECT count(*) FROM url WHERE state='pending'").fetchone()[0])
        return 0

    where = "state='skipped' AND (note IS NULL OR note='')"
    rows = conn.execute(f"SELECT id, canon, depth FROM url WHERE {where}").fetchall()
    reasons: dict[str, int] = {}
    for _id, canon, depth in rows:
        if depth > 12:
            r = "depth>12"
        elif len(canon) > 400:
            r = "len>400"
        else:
            r = "params>5"
        reasons[r] = reasons.get(r, 0) + 1
    print(f"待放行 {len(rows)} 条：{reasons}")
    if not apply:
        print("（只报告。加 --apply 才会改库）")
        return 0
    conn.execute("BEGIN")
    conn.executemany(
        "UPDATE url SET state='pending', next_try_ts=0, note='rescued:depth' WHERE id=?",
        ((r[0],) for r in rows),
    )
    conn.commit()
    left = conn.execute("SELECT count(*) FROM url WHERE state='pending'").fetchone()[0]
    print(f"已置回 pending：{len(rows)} 条；当前 pending 合计 {left} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
