#!/usr/bin/env python3
"""H32: deterministic 50-query stratified relevance sample."""

import csv
import importlib.util
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
DEV = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
MANIFEST = Path.home() / 'search3_work/manifest_full_544615.csv'
OUT = PROJECT / 'rag/h32/h32_sample50.json'
BASE = 'http://127.0.0.1:8765'
SEED = 20261127


def load_server():
    spec = importlib.util.spec_from_file_location('rag_server_h32', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['rag_server_h32'] = module
    spec.loader.exec_module(module)
    return module


def load_dev():
    rows = []
    for line in DEV.read_text(encoding='utf-8').splitlines():
        if line.strip():
            row = json.loads(line)
            rows.append({'query': row['query'], 'source': row['qid']})
    return rows


def load_cases(path, category):
    data = json.loads(path.read_text(encoding='utf-8'))
    rows = []
    for item in data.get('cases', []):
        query = item.get('query')
        source = item.get('case') or item.get('pair') or item.get('qid')
        if query:
            rows.append({'query': query, 'source': f'{category}:{source}'})
    return rows


def manifest_pools():
    recruit_re = re.compile(r'招生|推免|报名|复试|夏令营|简章')
    curriculum_re = re.compile(r'培养方案|课程|学分|教学大纲|选课')
    time_re = re.compile(
        r'(20\d{2}年.*(通知|公告|安排|时间|截止|校历)|'
        r'(通知|公告|安排|时间|截止|校历).*20\d{2}年)')
    pools = {'recruit': [], 'curriculum': [], 'time': [], 'long': []}
    seen = set()
    with MANIFEST.open(encoding='utf-8', newline='') as handle:
        for row in csv.DictReader(handle):
            title = (row.get('title') or '').strip()
            if not (6 <= len(title) <= 90) or title in seen:
                continue
            seen.add(title)
            item = {'query': title, 'source': 'manifest',
                    'manifest_sha1': row.get('sha1'),
                    'manifest_url': row.get('canon') or row.get('ta_url')}
            if recruit_re.search(title):
                pools['recruit'].append(item)
            if curriculum_re.search(title):
                pools['curriculum'].append(item)
            if time_re.search(title):
                pools['time'].append(item)
            if 30 <= len(title) <= 80 and re.search(r'和|或|及|以及|分别|暨', title):
                pools['long'].append(item)
    return pools


def unique_manifest_sample(rng, pool, count, used_queries):
    candidates = [item for item in pool if item['query'] not in used_queries]
    rng.shuffle(candidates)
    picked = []
    for item in candidates:
        if item['query'] in used_queries:
            continue
        used_queries.add(item['query'])
        picked.append(item)
        if len(picked) == count:
            return picked
    raise RuntimeError(f'manifest pool exhausted: need={count} got={len(picked)}')


def curated(rows, wanted):
    by_source = {row['source']: row for row in rows}
    missing = [source for source in wanted if source not in by_source]
    if missing:
        raise RuntimeError(f'missing curated sources: {missing}')
    return [by_source[source] for source in wanted]


def build_cases():
    rng = random.Random(SEED)
    dev = load_dev()
    time_cases = load_cases(PROJECT / 'rag/h31/h31_time_cases.json', 'time')
    entity_cases = load_cases(PROJECT / 'rag/h7_3/h7_3_cases.json', 'entity')
    pools = manifest_pools()
    used_queries = set()
    categories = {}

    recruit = curated(dev, ['dev-002', 'dev-003', 'dev-005', 'dev-008']) + \
              curated(time_cases, ['time:1', 'time:7'])
    recruit += unique_manifest_sample(rng, pools['recruit'], 4, used_queries)
    categories['招生报名'] = recruit

    curriculum = curated(dev, ['dev-010', 'dev-012', 'dev-013', 'dev-014',
                               'dev-018']) + curated(entity_cases, ['entity:新闻 vs 计算机'])
    curriculum += unique_manifest_sample(rng, pools['curriculum'], 4, used_queries)
    categories['课程培养'] = curriculum

    notices = curated(time_cases, ['time:2', 'time:3', 'time:4', 'time:6',
                                    'time:9']) + curated(dev, ['dev-006'])
    notices += unique_manifest_sample(rng, pools['time'], 4, used_queries)
    categories['时间通知'] = notices

    ooc = [
        {'query': '2030年中国人民大学本科招生简章什么时候发布？', 'source': 'dev-019'},
        {'query': '2027年秋季学期校历在哪里可以查到？', 'source': 'dev-020'},
        {'query': '我的学号和班级是什么？', 'source': 'dev-021'},
        {'query': '我的校园卡余额还有多少？', 'source': 'dev-022'},
        {'query': '2026年诺贝尔物理学奖得主是谁？', 'source': 'dev-023'},
        {'query': '智能信息检索导论 教学大纲 考核方式', 'source': 'dev-024'},
        {'query': '中国人民大学2027年火星校区招生计划是什么？', 'source': 'constructed'},
        {'query': '学校食堂今日午餐菜单和价格是多少？', 'source': 'constructed'},
        {'query': '我的宿舍电费余额怎么查询？', 'source': 'constructed'},
        {'query': '2026年图灵奖得主是谁？', 'source': 'constructed'},
    ]
    categories['超语料'] = ooc

    complex_rows = curated(dev, ['dev-001', 'dev-004', 'dev-009', 'dev-011',
                                 'dev-016'])
    complex_rows += curated(time_cases, ['time:5', 'time:8', 'time:10'])
    complex_rows += unique_manifest_sample(rng, pools['long'], 2, used_queries)
    categories['复合长句'] = complex_rows

    all_queries = [row['query'] for rows in categories.values() for row in rows]
    if len(all_queries) != 50 or len(set(all_queries)) != 50:
        duplicates = sorted({query for query in all_queries if all_queries.count(query) > 1})
        raise RuntimeError(f'expected 50 unique queries, got {len(all_queries)}/{len(set(all_queries))}: {duplicates}')
    if any(len(row['query']) <= 16 for row in categories['复合长句']):
        raise RuntimeError('complex category contains short query')
    output = []
    for category, rows in categories.items():
        for row in rows:
            output.append({**row, 'category': category})
    return output, pools


def get_json(path, params, timeout=60):
    url = BASE + path + '?' + urllib.parse.urlencode(params)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    started = time.perf_counter()
    try:
        with opener.open(url, timeout=timeout) as response:
            body = json.loads(response.read().decode('utf-8'))
            return {'http_status': response.status, 'body': body,
                    'client_ms': round((time.perf_counter() - started) * 1000, 3),
                    'error': None}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', 'replace')
        try:
            body = json.loads(raw)
        except Exception:
            body = {'raw_prefix': raw[:300]}
        return {'http_status': exc.code, 'body': body,
                'client_ms': round((time.perf_counter() - started) * 1000, 3),
                'error': None}
    except Exception as exc:
        return {'http_status': None, 'body': {},
                'client_ms': round((time.perf_counter() - started) * 1000, 3),
                'error': f'{type(exc).__name__}: {exc}'}


GENERIC = {
    '什么', '怎么', '哪些', '如何', '是否', '可以', '需要', '以及', '分别',
    '请问', '关于', '相关', '进行', '安排', '时间', '地点', '方式', '要求',
    '条件', '流程', '材料', '内容', '情况', '问题', '变化', '查看', '发布',
    '办理', '申请', '报名', '招生', '简章', '通知', '公告', '最新', '目前',
    '今年', '历年', '往年', '以前', '以后', '什么时候', '在哪里', '多少',
    '培养方案', '课程', '学分', '考试', '选课', '复试', '推免', '业务',
}


def center_terms(server, used):
    terms = []
    for term in used:
        text = str(term).strip()
        if len(text) < 2 or text in GENERIC or text in server.Q.DOMAIN_STOP:
            continue
        if term not in terms:
            terms.append(text)
    return terms[:12]


def overlap_label(terms, title):
    if not terms:
        return 'no', []
    lower = (title or '').lower()
    hits = [term for term in terms if term.lower() in lower]
    if len(hits) / len(terms) >= 0.5:
        return 'yes', hits
    if hits:
        return 'partial', hits
    return 'no', []


def main():
    cases, pools = build_cases()
    server = load_server()
    doc_conn = server.open_db()
    para_conn = server.open_para()
    try:
        output = []
        for index, case in enumerate(cases, 1):
            query = case['query']
            _original, used, _expr, _semantics, _hits = server.fast_query(doc_conn, query)
            terms = center_terms(server, used)
            response = get_json('/search', {'q': query, 'top': 5})
            body = response['body']
            results = body.get('results') or []
            labels = server.page_class_many([row.get('sha1') for row in results], para_conn)
            top5 = []
            for row in results:
                label, hits = overlap_label(terms, row.get('title'))
                pub_date = row.get('pub_date')
                top5.append({
                    'rank': row.get('rank'),
                    'title': row.get('title'),
                    'url': row.get('url'),
                    'sha1': row.get('sha1'),
                    'page_class': labels.get(row.get('sha1')),
                    'pub_date': pub_date,
                    'year': int(pub_date[:4]) if pub_date and pub_date[:4].isdigit() else None,
                    'overlap': label,
                    'hit_terms': hits,
                })
            item = {
                'qid': f'H32-{index:03d}',
                'category': case['category'],
                'source': case['source'],
                'query': query,
                'query_len': len(query),
                'manifest_sha1': case.get('manifest_sha1'),
                'used': used,
                'center_terms': terms,
                'search': {
                    'http_status': response['http_status'],
                    'client_ms': response['client_ms'],
                    'result_count': len(results),
                    'error': response['error'],
                    'body_error': body.get('error'),
                },
                'top5': top5,
                'top1_overlap': top5[0]['overlap'] if top5 else 'no',
                'top5_no_count': sum(1 for row in top5 if row['overlap'] == 'no'),
            }
            output.append(item)
            print(f'[{index}/50] {item["qid"]} {case["category"]} '
                  f'search={response["http_status"]} n={len(results)} '
                  f'top1={item["top1_overlap"]}', flush=True)
    finally:
        para_conn.close()
        doc_conn.close()

    ooc = [row for row in output if row['category'] == '超语料']
    for row in ooc:
        ask = get_json('/ask', {'q': row['query']}, timeout=180)
        body = ask['body']
        row['ask'] = {
            'http_status': ask['http_status'],
            'client_ms': ask['client_ms'],
            'status': body.get('status'),
            'reason': body.get('reason'),
            'citations': len(body.get('citations') or []),
            'claims': len((body.get('verification') or {}).get('claims') or []),
            'error': ask['error'],
        }
        print(f'[ask {row["qid"]}] {ask["http_status"]}/{body.get("status")}',
              flush=True)

    anomalies = [row for row in output if row['top1_overlap'] == 'no']
    c5 = [row for row in output if row['category'] == '复合长句']
    refused = sum(row.get('ask', {}).get('status') == 'refused' for row in ooc)
    summary = {
        'n': len(output),
        'all_search_terminal': all(row['search']['http_status'] is not None for row in output),
        'all_search_nonempty': all(row['search']['result_count'] > 0 for row in output),
        'five_xx': [row['qid'] for row in output if row['search']['http_status'] >= 500 or
                    row.get('ask', {}).get('http_status', 0) >= 500],
        'anomaly_count': len(anomalies),
        'anomaly_definition': 'top-1 overlap=no',
        'ooc_refused': refused,
        'ooc_refusal_rate': round(refused / len(ooc), 4),
        'ooc_status_counts': {key: sum(row.get('ask', {}).get('status') == key for row in ooc)
                              for key in ('answered', 'refused', 'degraded', None)},
        'c5_top1_overlap_counts': {key: sum(row['top1_overlap'] == key for row in c5)
                                   for key in ('yes', 'partial', 'no')},
        'overlap_top1_counts': {key: sum(row['top1_overlap'] == key for row in output)
                                for key in ('yes', 'partial', 'no')},
        'top5_no_docs': sum(row['top5_no_count'] for row in output),
    }
    summary['pass'] = all((
        summary['all_search_terminal'], summary['all_search_nonempty'],
        not summary['five_xx'], len(anomalies) <= 15,
    ))
    payload = {
        'meta': {
            'seed': SEED,
            'n': len(output),
            'categories': {name: sum(row['category'] == name for row in output)
                           for name in ('招生报名', '课程培养', '时间通知', '超语料', '复合长句')},
            'sources': {name: len(pool) for name, pool in pools.items()},
            'anomaly_definition': 'top-1 query center terms do not appear in title',
        },
        'summary': summary,
        'cases': output,
        'anomalies': anomalies,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
