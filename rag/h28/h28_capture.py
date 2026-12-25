#!/usr/bin/env python3
"""H28 read-only live capture for the two judge-profile queries."""

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path


OUT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag/h28/h28_live.json')
QUERIES = [
    ('dev-018', '以同等学力申请硕士学位，课程考试有什么要求？'),
    ('test-010', '2013-2014学年第一学期本科生选课的时间安排是什么？'),
]


def main():
    output = []
    for qid, query in QUERIES:
        url = 'http://127.0.0.1:8765/ask?' + urllib.parse.urlencode({'q': query})
        started = time.perf_counter()
        with urllib.request.urlopen(url, timeout=180) as response:
            item = json.loads(response.read().decode('utf-8'))
        item['_qid'] = qid
        item['_client_elapsed_ms'] = round((time.perf_counter() - started) * 1000, 3)
        claims = (item.get('verification') or {}).get('claims') or []
        print(qid, item.get('status'), item.get('judge_ms'), len(claims),
              [len(claim.get('text') or '') for claim in claims])
        output.append(item)
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(OUT)


if __name__ == '__main__':
    main()
