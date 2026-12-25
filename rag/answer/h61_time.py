#!/usr/bin/env python3
"""H61: replay the ten time-intent queries through the live /search API."""
import json, os, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
OUT = PROJECT / 'rag/answer/h61_time_cases.json'
QUERIES = [
    '中国人民大学2023年接收推免生的报名方式是什么？',
    '2013-2014学年秋季学期选课时间是怎么安排的？',
    '中国人民大学最新本科招生简章在哪里查看？',
    '今年商学院EMBA复试报到时间是什么时候？',
    '2020年以前同等学力人员申请硕士学位课程考试有什么要求？',
    '2027年秋季学期校历什么时候发布？',
    '中国人民大学高瓴人工智能学院2022年优秀大学生夏令营申请条件是什么？',
    '2019年校级境外交换学习项目面试地点在哪里？',
    '目前在职女职工特殊疾病互助保障活动怎么办理？',
    '历年统计与大数据研究院硕士复试报到安排有什么变化？',
]

def get(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(urllib.request.Request(url, headers={'Accept': 'application/json'}), timeout=30) as r:
        return r.status, json.loads(r.read().decode('utf-8'))

rows = []
for i, q in enumerate(QUERIES, 1):
    url = 'http://127.0.0.1:8765/search?' + urllib.parse.urlencode({'q': q, 'top': 5})
    try:
        status, body = get(url)
    except Exception as exc:
        rows.append({'case': i, 'query': q, 'http_status': None, 'error': f'{type(exc).__name__}: {exc}'})
        print(f'[{i}/10] ERROR {exc}', flush=True)
        continue
    results = body.get('results') or []
    rows.append({
        'case': i, 'query': q, 'http_status': status,
        'time_intent': body.get('time_intent'), 'time_changed': body.get('time_changed'),
        'time_reordered': body.get('time_reordered'), 'time_meta': body.get('time_meta'),
        'semantics': body.get('semantics'), 'dedupe_removed': (body.get('search_dedupe') or {}).get('removed'),
        'top5': [{'rank': r.get('rank'), 'sha1': r.get('sha1'), 'title': r.get('title'),
                  'pub_date': r.get('pub_date'), 'validity': r.get('validity')} for r in results],
    })
    print(f'[{i}/10] {body.get("time_intent")} changed={body.get("time_changed")} n={len(results)} dedupe={rows[-1]["dedupe_removed"]}', flush=True)

ok = [r for r in rows if r.get('http_status') == 200 and len(r.get('top5') or []) == 5]
payload = {'generated_at_utc': datetime.now(timezone.utc).isoformat(), 'server_version': 'h51-20261128',
           'endpoint': '/search', 'cases': rows, 'pass_count': len(ok), 'total': len(rows)}
tmp = OUT.with_suffix('.json.tmp')
tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
os.replace(tmp, OUT)
print('pass', len(ok), '/', len(rows))
