#!/usr/bin/env python3
"""Verify sanitized submission xlsx against the raw HTML and near-dup rules."""

import argparse
import json
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, '~/search3_work/logs')
sys.path.insert(0, str(Path(__file__).resolve().parent))
import query_full_index_v2 as qv
import run_pilot_1000 as pilot

ILLEGAL = re.compile(r'[\x00-\x08\x0B\x0C\x0E-\x1F]')
FORBIDDEN = ('\ufffd', '锟斤拷', '烫烫烫', 'ï¿½')


def clean(value):
    return ILLEGAL.sub('', value)


def expected_content(html):
    return clean(html)[:32000].replace('\ufffd', '')


def shingles(text, n=8):
    text = re.sub(r'\s+', '', text)
    return {text[i:i + n] for i in range(max(1, len(text) - n + 1))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--manifest', default='~/search3_work/manifest_full_544615.csv')
    args = ap.parse_args()
    url2sha = {}
    with open(args.manifest, encoding='utf-8', newline='') as fh:
        for row in __import__('csv').DictReader(fh):
            url2sha[row['ta_url']] = row['sha1']
    report = {'runs': {}, 'errors': []}
    for run in ('A', 'B'):
        path = Path(args.dir) / f'run_{run}.xlsx'
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        values = list(ws.iter_rows(values_only=True))
        wb.close()
        header = values[0]
        data = values[1:]
        rr = {
            'file': str(path), 'rows': len(data), 'header': list(header),
            'id_ok': False, 'rank_ok': False, 'urls_ok': 0,
            'urls_missing': 0, 'empty_content': 0, 'over_max': 0,
            'content_prefix_mismatch': 0, 'replacement_chars': 0,
            'forbidden_content_rows': 0, 'same_sha1_dups': 0,
            'near_dup_pairs': 0, 'query_count': 0,
        }
        if list(header) != ['id', 'query', 'rank', 'URL', 'content']:
            report['errors'].append(f'{run}: header')
        rr['id_ok'] = [r[0] for r in data] == list(range(1, len(data) + 1))
        groups = []
        current = None
        for row in data:
            if current is None or row[1] != current[0]:
                current = [row[1], []]
                groups.append(current)
            current[1].append(row)
        rr['query_count'] = len(groups)
        rr['rank_ok'] = all([x[2] for x in group[1]] == list(range(1, len(group[1]) + 1))
                            for group in groups)
        for _, group in groups:
            shas = []
            texts = []
            for row in group:
                _, _, _, url, content = row
                content = content or ''
                sha = url2sha.get(url)
                rr['urls_ok' if sha else 'urls_missing'] += 1
                if sha:
                    shas.append(sha)
                if not content:
                    rr['empty_content'] += 1
                if len(content) > 32000:
                    rr['over_max'] += 1
                rr['replacement_chars'] += content.count('\ufffd')
                if any(token in content for token in FORBIDDEN):
                    rr['forbidden_content_rows'] += 1
                if sha:
                    raw = (qv.HTML_DIR / sha[:2] / f'{sha}.html').read_bytes()
                    html = qv.b2.decode_html(raw)
                    if content != expected_content(html):
                        rr['content_prefix_mismatch'] += 1
                    parser = pilot.TreeBuilder()
                    parser.feed(html)
                    parser.close()
                    texts.append(re.sub(r'\s+', ' ', pilot.extract_text(parser.root)).strip())
                else:
                    texts.append('')
            rr['same_sha1_dups'] += len(shas) - len(set(shas))
            for i in range(len(texts)):
                left = shingles(texts[i]) if texts[i] else set()
                for j in range(i + 1, len(texts)):
                    right = shingles(texts[j]) if texts[j] else set()
                    if left and right and len(left & right) / max(1, len(left | right)) >= 0.8:
                        rr['near_dup_pairs'] += 1
        report['runs'][run] = rr
        print(run, rr)
    (Path(args.dir) / 'verify_report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
