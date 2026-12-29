#!/usr/bin/env python3
"""Eight-item compliance audit for the final submission package."""

import argparse
import json
import zipfile
from pathlib import Path

from openpyxl import load_workbook


def load_run(path):
    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    values = list(ws.iter_rows(values_only=True))
    wb.close()
    return list(values[0]), values[1:]


def query_groups(rows):
    groups = []
    current = None
    for row in rows:
        if current is None or row[1] != current[0]:
            current = [row[1], []]
            groups.append(current)
        current[1].append(row)
    return groups


def iter_temp_urls(path):
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            value = line.strip()
            if not value.startswith('"url"'):
                continue
            _, raw = value.split(':', 1)
            yield json.loads(raw.strip().rstrip(','))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--test-queries', required=True)
    ap.add_argument('--temp-urls', required=True)
    ap.add_argument('--student-id', default='IsukaShinji')
    ap.add_argument('--name', default='IsukaShinji')
    args = ap.parse_args()
    root = Path(args.dir)
    expected_names = [f'{args.student_id}{args.name}_run1.xlsx',
                      f'{args.student_id}{args.name}_run2.xlsx']
    zip_path = root / f'{args.student_id}{args.name}_作业3.zip'
    test = json.loads(Path(args.test_queries).read_text(encoding='utf-8'))
    expected_queries = [item['query'] for uid in test for item in uid['queries']]
    runs = {name: load_run(root / name) for name in ('run_A.xlsx', 'run_B.xlsx')}
    verify = json.loads((root / 'verify_report.json').read_text(encoding='utf-8'))
    report = {'items': {}, 'details': {}}

    zip_names = zipfile.ZipFile(zip_path).namelist() if zip_path.exists() else []
    report['items']['1_files_and_package'] = (
        zip_path.exists() and sorted(zip_names) == sorted(expected_names)
        and all((root / name).is_file() and (root / name).stat().st_size > 0
                for name in expected_names))
    report['details']['1_files_and_package'] = {
        'zip': str(zip_path), 'zip_members': zip_names,
        'required_members': expected_names,
    }

    for run, (header, rows) in runs.items():
        groups = query_groups(rows)
        actual_queries = [group[0] for group in groups]
        run_key = run.split('_')[1].split('.')[0]
        vr = verify['runs'][run_key]
        item2 = header == ['id', 'query', 'rank', 'URL', 'content']
        item3 = [row[0] for row in rows] == list(range(1, len(rows) + 1))
        item4 = (len(groups) == 168 and all(len(group[1]) == 10 for group in groups)
                 and all([row[2] for row in group[1]] == list(range(1, 11))
                         for group in groups))
        item5 = actual_queries == expected_queries
        item7 = (vr['empty_content'] == 0 and vr['over_max'] == 0
                 and vr['content_prefix_mismatch'] == 0
                 and vr['replacement_chars'] == 0
                 and vr['forbidden_content_rows'] == 0)
        item8 = vr['same_sha1_dups'] == 0 and vr['near_dup_pairs'] == 0
        report['items'][f'{run}_header'] = item2
        report['items'][f'{run}_id'] = item3
        report['items'][f'{run}_rank'] = item4
        report['items'][f'{run}_query_exact'] = item5
        report['items'][f'{run}_content'] = item7
        report['items'][f'{run}_dedupe'] = item8
        first_diff = None
        for i in range(min(len(expected_queries), len(actual_queries))):
            if expected_queries[i] != actual_queries[i]:
                first_diff = (i, expected_queries[i], actual_queries[i])
                break
        report['details'][run] = {
            'rows': len(rows), 'queries': len(groups),
            'query_exact': item5,
            'first_query_diff': first_diff,
            'verify': vr,
        }

    urls = []
    for _, rows in runs.values():
        urls.extend(row[3] for row in rows)
    wanted = set(urls)
    found = set()
    temp_count = 0
    for url in iter_temp_urls(args.temp_urls):
        temp_count += 1
        if url in wanted:
            found.add(url)
    missing = sorted(wanted - found)
    report['items']['1_files_and_package'] = bool(report['items']['1_files_and_package'])
    item6 = not missing and temp_count == 753315
    report['items']['all_runs_url_in_temp'] = item6
    report['details']['urls'] = {
        'xlsx_url_rows': len(urls), 'xlsx_unique_urls': len(wanted),
        'temp_url_count': temp_count, 'found': len(found),
        'missing': len(missing), 'missing_sample': missing[:5],
    }
    report['items']['all_eight'] = (
        all(report['items'].get(f'run_{run}_{key}') for run in ('A.xlsx', 'B.xlsx')
            for key in ('header', 'id', 'rank', 'query_exact', 'content', 'dedupe'))
        and report['items']['1_files_and_package']
        and report['items']['all_runs_url_in_temp'])
    (root / 'submission_audit.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
