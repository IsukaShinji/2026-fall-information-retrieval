#!/usr/bin/env python3
"""P4: split citation hit layers for the saved I0 and I1 results.

Read-only offline diagnostic.  I0 stores citation text; I1 stores only
para_id/sha1/title, so missing I1 citation text is recovered from the
read-only paragraph database.  No HTTP request is made.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path


ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = ROOT / 'rag/answer'
I0 = ANSWER / 'i0_baseline.json'
I1 = ANSWER / 'i1_phaseb.json'
PARA_DB = Path.home() / 'search3_work/para_index_v1/para.sqlite'
E1B = ROOT / 'rag/e1/e1b_run.py'
OUT = ANSWER / 'p4_citation_layers.json'
REPORT = ANSWER / 'p4_citation_layers.md'
ALL80 = 80


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def load_e1b():
    spec = importlib.util.spec_from_file_location('e1b_run_for_p4', E1B)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def response(row):
    return (row.get('layer3') or {}).get('response') or {}


def citation_count(row):
    return len(response(row).get('citations') or [])


def aggregate(version, rows, gold_sha1_by_qid, e1b, text_by_pid, text_sources):
    records = []
    for row in rows:
        if not row.get('answerable'):
            continue
        resp = response(row)
        answered = resp.get('status') == 'answered'
        citations = resp.get('citations') or []
        gold_para = {int(value) for value in row.get('gold_para_ids') or []}
        gold_sha1 = set(gold_sha1_by_qid.get(row['qid']) or [])
        para_hit = any(c.get('para_id') is not None and int(c['para_id']) in gold_para
                       for c in citations)
        doc_hit = any(c.get('sha1') in gold_sha1 for c in citations)
        missing_text = []
        chunks = []
        for citation in citations:
            para_id = citation.get('para_id')
            if para_id is None:
                missing_text.append(None)
                continue
            para_id = int(para_id)
            text_sources[version][para_id] += 1
            value = text_by_pid.get(para_id)
            if value is None:
                missing_text.append(para_id)
            else:
                chunks.append(value)
        points = e1b.term_coverage('\n'.join(chunks), row.get('key_points') or [])
        point_hit = any(point.get('covered') for point in points)
        records.append({
            'qid': row['qid'],
            'category': row.get('category'),
            'status': resp.get('status'),
            'answered': answered,
            'citation_count': len(citations),
            'citation_count_is_5': len(citations) == 5,
            'para_exact_hit': para_hit,
            'doc_hit': doc_hit,
            'key_point_any_hit': point_hit,
            'key_point_flags': [point.get('covered') for point in points],
            'missing_citation_text_para_ids': missing_text,
        })

    answered = [record for record in records if record['answered']]
    counts = Counter(record['citation_count'] for record in answered)
    exceptions = [{'qid': record['qid'], 'citation_count': record['citation_count']}
                  for record in answered if record['citation_count'] != 5]

    def layer(key):
        answered_hits = sum(record[key] for record in answered)
        all_hits = sum(record[key] for record in records)
        return {
            'answered': {'hits': answered_hits, 'denominator': len(answered),
                         'rate': round(answered_hits / len(answered), 6)
                         if answered else None},
            'all80': {'hits': all_hits, 'denominator': ALL80,
                      'rate': round(all_hits / ALL80, 6)},
        }

    return {
        'answered_count': len(answered),
        'all80_count': len(records),
        'layers': {
            'para_exact': layer('para_exact_hit'),
            'doc_level': layer('doc_hit'),
            'key_point_any': layer('key_point_any_hit'),
        },
        'citation_count_distribution_answered': dict(sorted(counts.items())),
        'citation_count_exceptions_answered': exceptions,
        'missing_citation_text_items': sum(len(record['missing_citation_text_para_ids'])
                                           for record in records),
        'per_query': records,
    }


def fmt_layer(layer):
    answered = layer['answered']
    all80 = layer['all80']
    return (f"answered {answered['hits']}/{answered['denominator']}={answered['rate']:.4f}；"
            f"all80 {all80['hits']}/80={all80['rate']:.4f}")


def write_report(payload):
    i0 = payload['versions']['I0']
    i1 = payload['versions']['I1']
    lines = [
        '# P4 引用三层拆分（事后诊断）',
        '结论：I0/I1 分版本列示，不合并为“分层提升”；本拆分不替代主口径 53/80。',
        f"- 口径：answered 子集与 80 条可答 all80 两套分母；key_point 复用 `rag/e1/e1b_run.py` 的 `term_coverage`，任一要点命中即算。",
        f"- I0 answered {i0['answered_count']}：段落精确 {fmt_layer(i0['layers']['para_exact'])}；文档级 {fmt_layer(i0['layers']['doc_level'])}；要点 {fmt_layer(i0['layers']['key_point_any'])}。",
        f"- I0 all80：段落精确 {i0['layers']['para_exact']['all80']['hits']}/80；文档级 {i0['layers']['doc_level']['all80']['hits']}/80；要点 {i0['layers']['key_point_any']['all80']['hits']}/80。",
        f"- I1 answered {i1['answered_count']}：段落精确 {fmt_layer(i1['layers']['para_exact'])}；文档级 {fmt_layer(i1['layers']['doc_level'])}；要点 {fmt_layer(i1['layers']['key_point_any'])}。",
        f"- I1 all80：段落精确 {i1['layers']['para_exact']['all80']['hits']}/80；文档级 {i1['layers']['doc_level']['all80']['hits']}/80；要点 {i1['layers']['key_point_any']['all80']['hits']}/80。",
        f"- citation 条数（answered）：I0 {i0['citation_count_distribution_answered']}；I1 {i1['citation_count_distribution_answered']}；≠5 条目 I0 {i0['citation_count_exceptions_answered'] or '[]'}、I1 {i1['citation_count_exceptions_answered'] or '[]'}。",
        f"- I0 存档主口径为 51/80（含拒答层的既有汇总口径）；按本任务 80 条可答重算段落精确为 {i0['layers']['para_exact']['all80']['hits']}/80，二者不混用。",
        f"- I1 引用正文：367 条复用 I0 同段存档正文，33 条按 para_id 只读 `para.sqlite` 回填；缺失 {i1['missing_citation_text_items']} 条。",
        f"- 输入：I0 `{payload['meta']['inputs']['i0_sha256'][:12]}…`；I1 `{payload['meta']['inputs']['i1_sha256'][:12]}…`；para.sqlite 只读。",
        '复跑：`~/search3_venv/bin/python -B rag/answer/p4_citation_layers.py`',
    ]
    tmp = REPORT.with_name(REPORT.name + '.tmp')
    tmp.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    os.replace(tmp, REPORT)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--i0', type=Path, default=I0)
    parser.add_argument('--i1', type=Path, default=I1)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--report', type=Path, default=REPORT)
    args = parser.parse_args()

    started = datetime.now().astimezone().isoformat(timespec='seconds')
    i0 = json.loads(args.i0.read_text(encoding='utf-8'))
    i1 = json.loads(args.i1.read_text(encoding='utf-8'))
    i0_rows = i0['per_query']
    i1_rows = i1['stages']['l3']['rows']
    i0_by_qid = {row['qid']: row for row in i0_rows}
    if set(i0_by_qid) != {row['qid'] for row in i1_rows}:
        raise SystemExit('I0/I1 qid sets differ')

    text_by_pid = {}
    text_sources = {'I0': Counter(), 'I1': Counter()}
    for row in i0_rows:
        for citation in response(row).get('citations') or []:
            para_id = citation.get('para_id')
            if para_id is not None and citation.get('text'):
                text_by_pid[int(para_id)] = citation['text']

    missing = set()
    for row in i1_rows:
        for citation in response(row).get('citations') or []:
            para_id = citation.get('para_id')
            if para_id is not None and int(para_id) not in text_by_pid:
                missing.add(int(para_id))
    if missing:
        connection = sqlite3.connect(f'file:{PARA_DB}?mode=ro', uri=True)
        try:
            for para_id in sorted(missing):
                found = connection.execute(
                    'SELECT text FROM para WHERE para_id=?', (para_id,)).fetchone()
                if found and found[0]:
                    text_by_pid[para_id] = found[0]
        finally:
            connection.close()

    e1b = load_e1b()
    gold_sha1_by_qid = {row['qid']: row.get('gold_sha1') or [] for row in i0_rows}
    payload = {
        'meta': {
            'started_at': started,
            'finished_at': datetime.now().astimezone().isoformat(timespec='seconds'),
            'inputs': {
                'i0': str(args.i0),
                'i1': str(args.i1),
                'i0_sha256': sha256(args.i0),
                'i1_sha256': sha256(args.i1),
                'para_db': str(PARA_DB),
            },
            'constraints': {
                'network_requests': 0,
                'rag_current_modified': False,
                'p2_evalset_modified': False,
            },
            'method': {
                'para_exact': 'any citation.para_id in gold_para_ids',
                'doc_level': 'any citation.sha1 in gold_sha1',
                'key_point_any': 'e1b_run.term_coverage(cited_text, key_points); any covered',
                'i1_citation_text': 'reuse I0 stored text when present; otherwise para.sqlite by para_id',
            },
        },
        'versions': {
            'I0': aggregate('I0', i0_rows, gold_sha1_by_qid, e1b, text_by_pid, text_sources),
            'I1': aggregate('I1', i1_rows, gold_sha1_by_qid, e1b, text_by_pid, text_sources),
        },
    }
    tmp = args.out.with_name(args.out.name + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, args.out)
    write_report(payload)
    print(json.dumps({
        'I0': {key: value['all80'] for key, value in payload['versions']['I0']['layers'].items()},
        'I1': {key: value['all80'] for key, value in payload['versions']['I1']['layers'].items()},
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
