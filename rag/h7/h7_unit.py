#!/usr/bin/env python3
"""H7 unit checks: query entity extraction and same-category conflicts."""

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag' / 'current' / 'server.py'
OUT = PROJECT / 'rag' / 'h7' / 'h7_unit.json'


def load_server():
    spec = importlib.util.spec_from_file_location('rag_server_h7_unit', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['rag_server_h7_unit'] = module
    spec.loader.exec_module(module)
    return module


def main():
    server = load_server()
    extraction_cases = [
        ('硕士口译', '英语口译专业硕士培养方案', {'degree': ['硕士'], 'major': ['口译']}),
        ('博士', '博士招生简章', {'degree': ['博士']}),
        ('金融本科', '金融学本科招生', {'degree': ['本科'], 'major': ['金融']}),
        ('法学博士', '法学博士招生', {'degree': ['博士'], 'major': ['法学']}),
        ('新闻计算机', '新闻学院计算机专业', {'major': ['新闻', '计算机'],
                                         'college': ['新闻学院']}),
        ('会计硕士', '会计学硕士招生', {'degree': ['硕士'], 'major': ['会计']}),
        ('统计本科', '统计学院本科培养方案', {'degree': ['本科'], 'major': ['统计'],
                                          'college': ['统计学院']}),
        ('财政金融', '财政金融学院招生', {'college': ['财政金融学院']}),
        ('人工智能', '高瓴人工智能学院夏令营', {'major': ['人工智能'],
                                         'college': ['高瓴人工智能学院']}),
        ('推免', '2026届推免生报名', {'degree': ['推免']}),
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
        ('新闻vs计算机', '新闻本科培养方案', '计算机学院本科培养方案', '', True),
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
    payload = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'server_version': server.VERSION,
        'dictionary_counts': {category: len(terms)
                              for category, terms in server.ENTITY_TERMS.items()},
        'required': checks,
        'required_count': len(checks),
        'passed': sum(1 for item in checks if item['pass']),
        'pass': all(item['pass'] for item in checks) and len(checks) == 18,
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
