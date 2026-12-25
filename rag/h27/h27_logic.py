#!/usr/bin/env python3
"""H27: read-only AND/OR logic-parser comparison."""

import csv
import importlib.util
import json
import random
import re
import sqlite3
import sys
from pathlib import Path

import jieba


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
DOC_DB = Path.home() / 'search3_work/full_index_v2/full_index_544615_simhash.sqlite'
MANIFEST = Path.home() / 'search3_work/manifest_full_544615.csv'
DEV = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
OUT = PROJECT / 'rag/h27/h27_logic_compare.json'
SAMPLE_OUT = PROJECT / 'rag/h27/h27_sample30.json'
SEED = 20261127

OR_RE = re.compile(r'或者|还是|或|/')
AND_RE = re.compile(r'以及|和|与|及|、|\+|跟')
CONNECTOR_RE = re.compile(r'或者|还是|或|/|以及|和|与|及|、|\+|跟')
SHARED_SUFFIX_RE = re.compile(
    r'^(.{1,20}?)(的.{1,20}|类?专业|申请|报名|条件|方案|招生|选课|'
    r'报考|要求|流程|时间|方式|材料|资格|政策|规定|名单|考试|复试|初试)$')
DOMAIN_STOP = {'中国人民大学', '人大'}
FUNCTION_STOP = {
    '的', '了', '和', '与', '及', '或', '以及', '跟', '在', '是', '有',
    '为', '对', '什么', '怎么', '哪些', '如何', '年', '月', '日', '吗',
    '呢', '吧', '啊',
}

SEARCH_SQL = '''SELECT d.sha1,d.url,d.title,d.pagerank,d.body_len,d.simhash,
                       bm25(fts,?,?) AS bm25
                FROM fts JOIN doc d ON d.doc_id=fts.rowid
                WHERE fts MATCH ? AND d.body_len>=50
                ORDER BY bm25 LIMIT ?'''


def load_server():
    spec = importlib.util.spec_from_file_location('h27_server', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['h27_server'] = module
    spec.loader.exec_module(module)
    return module


def tokenize(text):
    tokens = []
    for token in jieba.cut(text or ''):
        token = token.strip()
        if not token or token in DOMAIN_STOP:
            continue
        if not re.search(r'[0-9A-Za-z\u4e00-\u9fff]', token):
            continue
        if token in FUNCTION_STOP:
            continue
        tokens.append(token)
    return tokens


def quote(term):
    return '"' + term.replace('"', '""') + '"'


def expand_shared_suffix(query):
    """Turn 'A 或 B 的 C' into 'A 的 C 或 B 的 C' for fair branch comparison."""
    matches = list(CONNECTOR_RE.finditer(query))
    if not matches:
        return query, None
    last = matches[-1]
    right = query[last.end():].strip()
    match = SHARED_SUFFIX_RE.match(right)
    if not match:
        return query, None
    head, suffix = match.group(1).strip(), match.group(2).strip()
    if not head or not suffix:
        return query, None
    prefix = query[:last.start()]
    pieces = re.split('(' + CONNECTOR_RE.pattern + ')', prefix)
    normalized = []
    for piece in pieces:
        if not piece:
            continue
        if CONNECTOR_RE.fullmatch(piece):
            normalized.append(piece)
        else:
            atom = piece.strip()
            normalized.append(atom if atom.endswith(suffix) else atom + suffix)
    normalized.append(query[last.start():last.end()])
    normalized.append(head + suffix)
    return ''.join(normalized), suffix


def split_connectors(query):
    or_parts = [part.strip() for part in OR_RE.split(query) if part.strip()]
    branches = []
    for part in or_parts:
        and_parts = [x.strip() for x in AND_RE.split(part) if x.strip()]
        branches.append(and_parts or [part])
    return branches


def segment_clause(segment):
    terms = tokenize(segment)
    if not terms:
        return None, []
    return ' AND '.join(quote(t) for t in terms), terms


def build_modes(query):
    normalized, suffix = expand_shared_suffix(query)
    raw_branches = split_connectors(query)
    branches = split_connectors(normalized) if suffix else raw_branches
    and_clauses, all_terms = [], []
    or_clauses = []
    for branch in raw_branches:
        branch_clauses = []
        for segment in branch:
            clause, terms = segment_clause(segment)
            if clause:
                branch_clauses.append(clause)
                all_terms.extend(t for t in terms if t not in all_terms)
        if branch_clauses:
            and_clauses.extend(branch_clauses)

    for branch in branches:
        branch_clauses = []
        for segment in branch:
            clause, _terms = segment_clause(segment)
            if clause:
                branch_clauses.append(clause)
        if branch_clauses:
            or_clauses.append('(' + ' AND '.join(branch_clauses) + ')')
    return {
        'normalized_query': normalized,
        'shared_suffix': suffix,
        'branches': branches,
        'and_branches': raw_branches,
        'terms': all_terms,
        'and_expr': ' AND '.join(and_clauses) if and_clauses else '',
        'or_expr': ' OR '.join(or_clauses) if or_clauses else '',
        'and_segments': len(and_clauses),
        'or_segments': len(or_clauses),
    }


def count_hits(conn, expr):
    if not expr:
        return 0
    try:
        return int(conn.execute(
            'SELECT count(*) FROM fts WHERE fts MATCH ?', (expr,)).fetchone()[0])
    except sqlite3.Error:
        return -1


def search(conn, expr, limit=10):
    if not expr:
        return []
    rows = conn.execute(SEARCH_SQL, (3.0, 1.0, expr, limit)).fetchall()
    return [{'rank': index + 1, 'sha1': row[0], 'url': row[1],
             'title': row[2], 'score': round(-float(row[6]), 6)}
            for index, row in enumerate(rows)]


def load_dev_queries():
    result = {}
    with open(DEV, encoding='utf-8') as handle:
        for line in handle:
            if not line.strip():
                continue
            item = json.loads(line)
            result[item['query']] = item
    return result


def gold_rank(item, top10):
    if not item:
        return None
    gold = set(item.get('gold_urls') or [])
    for row in top10:
        if row['url'] in gold:
            return row['rank']
    return 0


def run_cases(server, conn, cases, dev):
    output = []
    for query in cases:
        parsed = build_modes(query)
        _original, used, expr, semantics, nhits = server.fast_query(conn, query)
        modes = {
            'current': {
                'semantics': semantics,
                'expr': expr,
                'used': used,
                'hits': count_hits(conn, expr),
                'top10': search(conn, expr, 10),
            },
            'explicit_and': {
                'expr': parsed['and_expr'],
                'hits': count_hits(conn, parsed['and_expr']),
                'top10': search(conn, parsed['and_expr'], 10),
            },
            'explicit_or': {
                'expr': parsed['or_expr'],
                'hits': count_hits(conn, parsed['or_expr']),
                'top10': search(conn, parsed['or_expr'], 10),
            },
        }
        for mode in modes.values():
            mode['gold_rank'] = gold_rank(dev.get(query), mode['top10'])
        output.append({'query': query, 'parse': parsed, 'modes': modes,
                       'dev_qid': (dev.get(query) or {}).get('qid')})
    return output


def sample_manifest(seed, count):
    rng = random.Random(seed)
    reservoir = []
    seen = 0
    with open(MANIFEST, encoding='utf-8', newline='') as handle:
        for row in csv.DictReader(handle):
            title = (row.get('title') or '').strip()
            if not title:
                continue
            seen += 1
            item = {'sha1': row.get('sha1'), 'url': row.get('canon') or row.get('ta_url'),
                    'title': title}
            if len(reservoir) < count:
                reservoir.append(item)
            else:
                index = rng.randrange(seen)
                if index < count:
                    reservoir[index] = item
    return reservoir


def run_sample(server, conn, items, top=5):
    output = []
    for item in items:
        query = item['title']
        _original, used, expr, semantics, nhits = server.fast_query(conn, query)
        rows = search(conn, expr, top)
        central = [t for t in tokenize(query) if len(t) >= 2]
        central_set = set(central)
        overlaps = []
        for row in rows:
            title_terms = set(tokenize(row['title']))
            overlaps.append(len(central_set & title_terms))
        off_target = bool(central_set) and rows and max(overlaps, default=0) == 0
        output.append({
            'query': query,
            'manifest_sha1': item['sha1'],
            'manifest_url': item['url'],
            'semantics': semantics,
            'expr': expr,
            'used': used,
            'hits': count_hits(conn, expr),
            'top5': rows,
            'central_terms': central[:12],
            'title_overlap': overlaps,
            'off_target': off_target,
            'off_target_reason': ('no_shared_central_term' if off_target else None),
        })
    return output


def main():
    server = load_server()
    dev = load_dev_queries()
    cases = [
        '推免和统考的报名方式',
        '口译或笔译的培养方案',
        '金融/经济类专业',
        '计算机+人工智能',
        '艺术学院和新闻学院的招生',
        '博士或硕士的报考条件',
        '2023年和2024年的选课',
        '奖学金/助学金申请',
    ]
    conn = sqlite3.connect('file:' + str(DOC_DB) + '?mode=ro', uri=True)
    try:
        case_output = run_cases(server, conn, cases, dev)
        sampled = sample_manifest(SEED, 30)
        sample_output = run_sample(server, conn, sampled)
    finally:
        conn.close()
    logic = {
        'meta': {'mode': 'read-only', 'baseline': 'server.fast_query',
                 'parser': 'independent regex + jieba', 'cases': len(cases)},
        'cases': case_output,
    }
    sample = {
        'meta': {'source': str(MANIFEST), 'seed': SEED, 'count': len(sample_output),
                 'query_source': 'manifest title'},
        'items': sample_output,
        'off_target_count': sum(1 for item in sample_output if item['off_target']),
    }
    for path, payload in ((OUT, logic), (SAMPLE_OUT, sample)):
        tmp = path.with_suffix(path.suffix + '.tmp')
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                       encoding='utf-8')
        tmp.replace(path)
    print(json.dumps({
        'cases': [{'query': item['query'],
                   'current': (item['modes']['current']['semantics'],
                               item['modes']['current']['hits'],
                               len(item['modes']['current']['top10'])),
                   'and': (item['modes']['explicit_and']['hits'],
                           len(item['modes']['explicit_and']['top10'])),
                   'or': (item['modes']['explicit_or']['hits'],
                          len(item['modes']['explicit_or']['top10']))}
                  for item in case_output],
        'off_target_count': sample['off_target_count'],
    }, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
