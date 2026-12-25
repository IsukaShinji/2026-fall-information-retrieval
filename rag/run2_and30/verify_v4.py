#!/usr/bin/env python3
"""Verify and package the v4 two-run submission."""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
WORK = Path('~/search3_work')
sys.path.insert(0, str(PROJECT / '工具/search3'))
sys.path.insert(0, str(WORK / 'logs'))

import query_full_index_v2 as qv

STUDENT_ID = 'IsukaShinji'
STUDENT_NAME = 'IsukaShinji'
FROZEN_RUN1 = PROJECT / 'search3/提交_20261114/run1.xlsx'
FROZEN_SHA = 'a6941c79018601a28b3755971633e090263e6907b8df9257500041e4edf9a33a'
ILLEGAL = re.compile(r'[\x00-\x08\x0B\x0C\x0E-\x1F]')


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path, value):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, path)


def load_run(path):
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    return list(rows[0]), rows[1:]


def groups(rows):
    out = []
    current = None
    for row in rows:
        if current is None or row[1] != current[0]:
            current = [row[1], []]
            out.append(current)
        current[1].append(row)
    return out


def iter_temp_urls(path):
    with path.open(encoding='utf-8') as fh:
        for line in fh:
            value = line.strip()
            if not value.startswith('"url"'):
                continue
            _, raw = value.split(':', 1)
            yield json.loads(raw.strip().rstrip(','))


def shingles(text, n=8):
    text = re.sub(r'\s+', '', text)
    return {text[i:i + n] for i in range(max(1, len(text) - n + 1))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dir', default=str(Path(__file__).resolve().parent / 'build'))
    parser.add_argument('--queries-json', default=str(PROJECT / 'search3/work3/test_queries.json'))
    parser.add_argument('--temp-urls', default=str(PROJECT / 'search3/work3/temp_url.json'))
    parser.add_argument('--manifest', default=str(WORK / 'manifest_full_544615.csv'))
    args = parser.parse_args()
    outdir = Path(args.dir)

    expected_queries = [
        item['query']
        for uid in json.loads(Path(args.queries_json).read_text(encoding='utf-8'))
        for item in uid['queries']
    ]
    url2sha = {}
    with Path(args.manifest).open(encoding='utf-8', newline='') as fh:
        for row in csv.DictReader(fh):
            url2sha[row['ta_url']] = row['sha1']

    expected_names = [f'{STUDENT_ID}{STUDENT_NAME}_run1.xlsx', f'{STUDENT_ID}{STUDENT_NAME}_run2.xlsx']

    runs = {}
    for run in ('A', 'B'):
        path = outdir / f'run_{run}.xlsx'
        header, rows = load_run(path)
        runs[run] = {'path': path, 'header': header, 'rows': rows, 'groups': groups(rows)}

    wanted_urls = {row[3] for run in runs.values() for row in run['rows']}
    found_urls = set()
    temp_count = 0
    for url in iter_temp_urls(Path(args.temp_urls)):
        temp_count += 1
        if url in wanted_urls:
            found_urls.add(url)

    details = {}
    checks = {}
    text_cache = qv.TextCache()
    for run, data in runs.items():
        rows = data['rows']
        grouped = data['groups']
        header_ok = data['header'] == ['id', 'query', 'rank', 'URL', 'content']
        id_ok = [row[0] for row in rows] == list(range(1, len(rows) + 1))
        group_ok = (
            len(grouped) == 168
            and all(len(group[1]) == 10 for group in grouped)
            and all([row[2] for row in group[1]] == list(range(1, 11)) for group in grouped)
        )
        query_ok = [group[0] for group in grouped] == expected_queries
        empty = 0
        over_max = 0
        mismatch_sanitized = 0
        replacement_chars = 0
        forbidden_rows = 0
        same_sha1_dups = 0
        near_pairs = 0
        missing_urls = 0
        text_sets = {}
        for _, _, _, url, content in rows:
            content = content or ''
            empty += int(not content)
            over_max += int(len(content) > 32000)
            replacement_chars += content.count('\ufffd')
            forbidden_rows += int(bool(ILLEGAL.search(content)))
            sha1 = url2sha.get(url)
            if not sha1:
                missing_urls += 1
                continue
            raw = (qv.HTML_DIR / sha1[:2] / f'{sha1}.html').read_bytes()
            html = qv.b2.decode_html(raw)
            expected = ILLEGAL.sub('', html)[:32000].replace('\ufffd', '')
            mismatch_sanitized += int(content != expected)
            if sha1 not in text_sets:
                text_sets[sha1] = shingles(text_cache.text(sha1))
        for group in grouped:
            shas = [url2sha.get(row[3]) for row in group[1] if url2sha.get(row[3])]
            same_sha1_dups += len(shas) - len(set(shas))
            keys = [url2sha.get(row[3]) for row in group[1]]
            for i in range(len(keys)):
                for j in range(i + 1, len(keys)):
                    left = text_sets.get(keys[i], set())
                    right = text_sets.get(keys[j], set())
                    if left and right and len(left & right) / max(1, len(left | right)) >= 0.8:
                        near_pairs += 1
        checks[f'{run}_header'] = header_ok
        checks[f'{run}_ids'] = id_ok
        checks[f'{run}_groups'] = group_ok
        checks[f'{run}_queries'] = query_ok
        checks[f'{run}_content'] = (
            empty == 0 and over_max == 0 and mismatch_sanitized == 0
            and replacement_chars == 0 and forbidden_rows == 0
        )
        checks[f'{run}_dedupe'] = same_sha1_dups == 0 and near_pairs == 0
        details[run] = {
            'rows': len(rows),
            'queries': len(grouped),
            'header': data['header'],
            'empty_content': empty,
            'over_max': over_max,
            'sanitized_prefix_mismatch': mismatch_sanitized,
            'replacement_chars': replacement_chars,
            'forbidden_content_rows': forbidden_rows,
            'same_sha1_dups': same_sha1_dups,
            'near_dup_pairs': near_pairs,
            'urls_missing': missing_urls,
        }

    run1_sha = sha256(outdir / 'run_A.xlsx')
    checks['run1_frozen_hash'] = run1_sha == FROZEN_SHA
    checks['folder_files'] = all((outdir / name).is_file() and (outdir / name).stat().st_size > 0
                                 for name in expected_names)
    checks['temp_url_membership'] = not (wanted_urls - found_urls) and temp_count == 753315
    all_ok = all(checks.values())
    result = {
        'checks': checks,
        'details': details,
        'package': {
            'directory': str(outdir),
            'files': {
                name: {'size': (outdir / name).stat().st_size, 'sha256': sha256(outdir / name)}
                for name in expected_names
            },
            'run1_sha256': run1_sha,
            'run2_sha256': sha256(outdir / 'run_B.xlsx'),
            'frozen_run1_sha256': FROZEN_SHA,
            'run1_matches_frozen': sha256(outdir / 'run_A.xlsx') == sha256(FROZEN_RUN1),
        },
        'urls': {
            'xlsx_url_rows': sum(len(data['rows']) for data in runs.values()),
            'unique_urls': len(wanted_urls),
            'temp_url_count': temp_count,
            'found': len(found_urls),
            'missing': len(wanted_urls - found_urls),
        },
        'all_12_ok': all_ok,
    }
    atomic_json(outdir / 'verification_v4.json', result)
    lines = [
        '# v4 提交复核（2026-11-24）',
        '',
        f"- 结论：**{'全部通过' if all_ok else '未通过'}**",
        f"- 机制：AND 阈值 10 -> 30；run1 冻结，run2 新导出。",
        f"- 交付目录：`{outdir}`（不打包 zip；两份 xlsx 直接放文件夹）",
        f"- run1 SHA-256 `{result['package']['run1_sha256']}`（与冻结件一致：{result['package']['run1_matches_frozen']}）",
        f"- run2 SHA-256 `{result['package']['run2_sha256']}`",
        '',
        '| 检查 | 结果 |',
        '| --- | --- |',
    ]
    for name, value in checks.items():
        lines.append(f'| {name} | {value} |')
    lines += [
        '',
        '| run | rows | queries | empty | >32000 | sanitized mismatch | replacement chars | sha1 dups | near-dup pairs | URLs missing |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
    ]
    for run, item in details.items():
        lines.append(
            f"| {run} | {item['rows']} | {item['queries']} | {item['empty_content']} | "
            f"{item['over_max']} | {item['sanitized_prefix_mismatch']} | {item['replacement_chars']} | "
            f"{item['same_sha1_dups']} | {item['near_dup_pairs']} | {item['urls_missing']} |"
        )
    tmp = outdir / 'verification_v4.md.tmp'
    tmp.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    os.replace(tmp, outdir / 'verification_v4.md')
    print(json.dumps({'all_12_ok': all_ok, 'checks': checks, 'package': result['package']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
