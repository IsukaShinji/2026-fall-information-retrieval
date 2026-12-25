#!/usr/bin/env python3
"""H7.3 unit checks: canonical legal majors and masked entity extraction."""

import importlib.util
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag' / 'current' / 'server.py'
OUT = PROJECT / 'rag' / 'h7_3' / 'h7_3_unit.json'


def load_server():
    spec = importlib.util.spec_from_file_location('rag_server_h7_3_unit', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['rag_server_h7_3_unit'] = module
    spec.loader.exec_module(module)
    return module


def main():
    server = load_server()
    extraction_cases = [
        ('硕士口译', '英语口译专业硕士培养方案', {'degree': ['硕士'], 'major': ['口译']}),
        ('博士', '博士招生简章', {'degree': ['博士']}),
        ('金融本科', '金融学本科招生', {'degree': ['本科'], 'major': ['金融']}),
        ('法学博士', '法学博士招生', {'degree': ['博士'], 'major': ['法学']}),
        ('新闻计算机', '新闻学院计算机专业', {'major': ['计算机'],
                                         'college': ['新闻学院']}),
        ('会计硕士', '会计学硕士招生', {'degree': ['硕士'], 'major': ['会计']}),
        ('统计本科', '统计学院本科培养方案', {'degree': ['本科'],
                                          'college': ['统计学院']}),
        ('财政金融', '财政金融学院招生', {'college': ['财政金融学院']}),
        ('人工智能', '高瓴人工智能学院夏令营', {'major': [],
                                         'college': ['高瓴人工智能学院']}),
        ('推免', '2026届推免生报名', {'degree': []}),
    ]
    extraction = []
    for name, query, expected in extraction_cases:
        got = server.extract_query_entities(query)
        ok = all(all(term in got.get(category, []) for term in terms)
                 for category, terms in expected.items())
        extraction.append({'name': name, 'query': query, 'expected': expected,
                           'got': got, 'pass': ok})

    conflict_cases = [
        ('口译vs笔译', '英语口译硕士', '英语笔译硕士培养方案', '', True),
        ('博士vs硕士', '博士招生', '硕士研究生招生简章', '', True),
        ('金融vs法律', '金融硕士招生', '法学硕士招生简章', '', True),
        ('新闻vs计算机', '新闻学本科培养方案', '计算机专业本科培养方案', '', True),
        ('会计vs统计', '会计硕士招生', '统计学硕士招生简章', '', True),
        ('口译命中', '英语口译硕士', '英语口译硕士培养方案', '', False),
        ('金融命中学院', '金融硕士招生', '财政金融学院金融硕士招生', '', False),
        ('跨类不判', '金融专业招生', '博士招生简章', '', False),
    ]
    conflict = []
    for name, query, title, first_para, expected in conflict_cases:
        entities = server.extract_query_entities(query)
        got = server.entity_conflict_terms(entities, title, first_para)
        conflict.append({'name': name, 'query': query, 'title': title,
                         'first_para': first_para, 'entities': entities,
                         'conflicts': got, 'expected': expected,
                         'pass': bool(got) is expected})

    checks = [
        {'check': f'extract:{item["name"]}', **item} for item in extraction
    ] + [
        {'check': f'conflict:{item["name"]}', **item} for item in conflict
    ]

    master_entities = server.extract_query_entities('硕士研究生招生')
    master_conflict = server.entity_conflict_terms(
        master_entities, '博士研究生招生简章', '')
    checks.append({
        'check': 'h7.1:硕士vs博士研究生',
        'entities': master_entities,
        'conflicts': master_conflict,
        'pass': master_entities.get('degree') == ['硕士'] and
                '研究生' not in master_entities.get('degree', []) and
                bool(master_conflict.get('degree')),
    })

    insurance = server.extract_query_entities('医疗保险报销比例')
    checks.append({
        'check': 'h7.1:医疗保险不抽保险',
        'entities': insurance,
        'pass': '保险' not in insurance.get('major', []),
    })

    history = server.extract_query_entities('历史学院招生')
    checks.append({
        'check': 'h7.1:历史学院不抽历史学',
        'entities': history,
        'pass': history.get('college') == ['历史学院'] and
                '历史学' not in history.get('major', []),
    })

    latest_query = '最新英语口译培养方案'
    latest = server.extract_query_entities(latest_query)
    latest_intent = server.parse_time_intent(latest_query)
    checks.append({
        'check': 'h7.1:最新口译仍做实体检查',
        'entities': latest,
        'intent': latest_intent,
        'entity_allowed': server.entity_constraint_allowed(latest_intent),
        'pass': '口译' in latest.get('major', []) and
                bool(server.entity_constraint_allowed(latest_intent)),
    })

    illegal = server.extract_query_entities('法律（非法学）')
    legal = server.extract_query_entities('法律（法学）')
    legal_conflict = server.entity_conflict_terms(illegal, '法律（法学）招生', '')
    reverse_conflict = server.entity_conflict_terms(legal, '法律（非法学）招生', '')
    checks.append({
        'check': 'h7.1:法律非法学与法学可区分',
        'illegal_entities': illegal,
        'legal_entities': legal,
        'conflicts': legal_conflict,
        'reverse_conflicts': reverse_conflict,
        'pass': illegal.get('major') == ['法律(非法学)'] and
                legal.get('major') == ['法律(法学)'] and
                bool(legal_conflict.get('major')) and
                bool(reverse_conflict.get('major')),
    })

    tuimian = server.extract_query_entities('推免生报名')
    checks.append({
        'check': 'h7.2:仅推免不触发实体召回',
        'entities': tuimian,
        'entity_active': bool(tuimian.get('degree') or tuimian.get('major')),
        'pass': not bool(tuimian.get('degree') or tuimian.get('major')),
    })

    news_college = server.extract_query_entities('新闻学院')
    checks.append({
        'check': 'h7.2:纯新闻学院不抽专业',
        'entities': news_college,
        'pass': news_college.get('college') == ['新闻学院'] and
                not news_college.get('major'),
    })

    master_illegal = server.extract_query_entities('法律硕士（非法学）')
    master_legal = server.extract_query_entities('法律硕士（法学）')
    master_illegal_conflict = server.entity_conflict_terms(
        master_illegal, '法律硕士（法学）招生', '')
    master_legal_conflict = server.entity_conflict_terms(
        master_legal, '法律硕士（非法学）招生', '')
    checks.append({
        'check': 'h7.3:法律硕士规范名与冲突',
        'illegal_entities': master_illegal,
        'legal_entities': master_legal,
        'conflicts': master_illegal_conflict,
        'reverse_conflicts': master_legal_conflict,
        'pass': master_illegal.get('major') == ['法律(非法学)'] and
                master_legal.get('major') == ['法律(法学)'] and
                bool(master_illegal_conflict.get('major')) and
                bool(master_legal_conflict.get('major')),
    })

    text_sha1 = 'h7_2_entity_text_many_50_paragraphs'
    memory = sqlite3.connect(':memory:')
    memory.execute('CREATE TABLE para (sha1 TEXT, para_id INTEGER, text TEXT)')
    memory.executemany(
        'INSERT INTO para VALUES (?,?,?)',
        [(text_sha1, para_id, f'p{para_id}') for para_id in range(50)])
    with server.ENTITY_TEXT_LOCK:
        server.ENTITY_TEXT_CACHE.clear()
    first_two = server.entity_text_many([text_sha1], memory)
    memory.close()
    checks.append({
        'check': 'h7.2:entity_text_many只取前两段',
        'returned_text': first_two.get(text_sha1),
        'pass': first_two.get(text_sha1) == 'p0\np1',
    })

    same_illegal = server.extract_query_entities('法律硕士（非法学）招生')
    same_illegal_conflict = server.entity_conflict_terms(
        same_illegal, '法律（非法学）培养方案', '')
    checks.append({
        'check': 'h7.3:硕士非法学与本科非法学不冲突',
        'query_entities': same_illegal,
        'conflicts': same_illegal_conflict,
        'pass': same_illegal.get('major') == ['法律(非法学)'] and
                not same_illegal_conflict,
    })

    legal_vs_illegal = server.extract_query_entities('法律硕士（法学）')
    legal_vs_illegal_conflict = server.entity_conflict_terms(
        legal_vs_illegal, '法律（非法学）培养方案', '')
    checks.append({
        'check': 'h7.3:法学硕士与非法学仍冲突',
        'query_entities': legal_vs_illegal,
        'conflicts': legal_vs_illegal_conflict,
        'pass': legal_vs_illegal.get('major') == ['法律(法学)'] and
                bool(legal_vs_illegal_conflict.get('major')),
    })
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server_version': server.VERSION,
        'dictionary_counts': {category: len(terms)
                              for category, terms in server.ENTITY_TERMS.items()},
        'required': checks,
        'required_count': len(checks),
        'passed': sum(1 for item in checks if item['pass']),
        'pass': all(item['pass'] for item in checks) and len(checks) == 29,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, OUT)
    print(json.dumps({'pass': payload['pass'], 'passed': payload['passed'],
                      'required': payload['required_count'],
                      'failed': [item['check'] for item in checks if not item['pass']]},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
