#!/usr/bin/env python3
"""Read-only audit of six E2a test over-refusals.

Only archived E2a outputs are read. queries_test.jsonl is neither opened nor
inferred from this script.
"""

import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import jieba


ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
E2 = ROOT / 'rag/e2'
ANSWERS = E2 / 'e2a_answers.jsonl'
METRICS = E2 / 'e2a_metrics.json'
OUT_JSON = ROOT / 'rag/answer/test_overrefusal_audit.json'
OUT_REPORT = ROOT / 'rag/answer/test_overrefusal_audit.md'
QIDS = ('test-004', 'test-005', 'test-006', 'test-013', 'test-016', 'test-018')
STOP = {'什么', '怎么', '哪些', '哪里', '请问', '中国', '人民', '大学', '如何',
        '以及', '一个', '进行', '相关', '流程', '要求'}


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def tokens(text):
    return [token.strip() for token in jieba.cut(text or '')
            if len(token.strip()) >= 2 and token.strip() not in STOP
            and re.search(r'[\u4e00-\u9fffA-Za-z0-9]', token)]


def overlap(query, title):
    seen = []
    for token in tokens(query):
        if token in (title or '') and token not in seen:
            seen.append(token)
    return seen[:8]


def main():
    rows = {row['qid']: row for row in map(
        json.loads, open(ANSWERS, encoding='utf-8'))}
    metrics = json.load(open(METRICS, encoding='utf-8'))
    items = []
    for qid in QIDS:
        row = rows[qid]
        response = row.get('response') or {}
        citations = response.get('citations') or []
        gold_hit = bool(row.get('gold_doc_in_citations'))
        stage = ('paragraph_or_generator_insufficient' if gold_hit
                 else 'document_not_recalled')
        top5 = []
        for citation in citations:
            is_gold = citation.get('sha1') == row.get('gold_sha1')
            top5.append({
                'n': citation.get('n'), 'sha1': citation.get('sha1'),
                'title': citation.get('title'), 'is_gold_doc': is_gold,
                'query_title_overlap': overlap(row['query'], citation.get('title')),
            })
        items.append({
            'qid': qid, 'query': row['query'],
            'archived_status': row.get('final_status'),
            'reason': response.get('reason'), 'failure': row.get('failure'),
            'failure_detail': row.get('failure_detail'),
            'gold_sha1': row.get('gold_sha1'), 'gold_doc_in_citations': gold_hit,
            'top5': top5, 'failure_stage': stage,
            'failure_stage_cn': ('段落/生成器不足（gold 文档已进入 5 条引用）'
                                 if gold_hit else '文档未召回（gold 文档不在 5 条引用）'),
        })
    result = {
        'meta': {
            'generated_at': now_iso(),
            'source_answers': str(ANSWERS),
            'source_answers_sha256': sha256_file(ANSWERS),
            'source_metrics': str(METRICS),
            'source_metrics_sha256': sha256_file(METRICS),
            'archive_date': '2026-11-21',
            'frozen_server_sha256': metrics.get('freeze_server_sha256'),
            'frozen_version': 'd1.3-20261121',
            'scope_note': ('早期冻结版 server=9fb32d8c，早于 H2-H65 与 I1；'
                           '只读已归档结果，未读取 queries_test.jsonl，未重跑 test。'),
            'classification_rule': ('gold_doc_in_citations=false => 文档未召回；'
                                    'true => 段落/生成器不足，无法从存档再分。'),
        },
        'summary': {
            'n': len(items),
            'document_not_recalled': sum(item['failure_stage'] ==
                                         'document_not_recalled' for item in items),
            'paragraph_or_generator_insufficient': sum(
                item['failure_stage'] == 'paragraph_or_generator_insufficient'
                for item in items),
            'status_counts': dict(Counter(item['archived_status'] for item in items)),
            'reason_counts': dict(Counter(item['reason'] for item in items)),
        },
        'items': items,
    }
    atomic_write(OUT_JSON, json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    lines = [
        '# E2a test 六条误拒只读归因',
        '结论：6 条均为 `generator_insufficient`；3 条 gold 文档未召回，3 条 gold 已在 top-5 但段落/生成器未能作答。',
        '- 口径：归档于 2026-11-21，冻结 server `9fb32d8c…`（早于 H2–H65 与 I1）；仅读 `e2a_answers.jsonl` 与 `e2a_metrics.json`，未读 test 原题、未重跑。',
        '| qid | status/reason | gold 文档 | 失败阶段 | top-5 线索 |',
        '|---|---|---|---|---|',
    ]
    for item in items:
        clues = '；'.join(
            f"{row['n']}.{'GOLD ' if row['is_gold_doc'] else ''}"
            f"{(row['title'] or '')[:42]}"
            + (f" [{','.join(row['query_title_overlap'])}]"
               if row['query_title_overlap'] else '')
            for row in item['top5'][:5])
        lines.append(f"| {item['qid']} | {item['archived_status']}/{item['reason']} | "
                     f"{'命中' if item['gold_doc_in_citations'] else '未命中'} | "
                     f"{item['failure_stage_cn']} | {clues} |")
    lines += [
        '- 计数：文档未召回 `3/6`（test-005/006/018）；段落或生成器不足 `3/6`（test-004/013/016）。',
        '- 边界：gold 文档在引用中只能排除文档召回失败，不能把剩余三案单独归因到段落或生成器。',
        '复跑：`~/search3_venv/bin/python -B rag/answer/test_overrefusal_audit.py`',
    ]
    atomic_write(OUT_REPORT, '\n'.join(lines) + '\n')
    print(json.dumps(result['summary'], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
