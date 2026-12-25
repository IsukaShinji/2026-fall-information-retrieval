#!/usr/bin/env python3
"""Create sanitized submission copies without overwriting canonical xlsx."""

import argparse
import json
import shutil
from pathlib import Path

from openpyxl import load_workbook


def sanitize(src, dst):
    wb = load_workbook(src)
    ws = wb.active
    rows = 0
    chars = 0
    for row in ws.iter_rows(min_row=2):
        cell = row[4]
        value = cell.value or ''
        count = value.count('\ufffd')
        if count:
            cell.value = value.replace('\ufffd', '')
            rows += 1
            chars += count
    wb.save(dst)
    wb.close()
    return rows, chars


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--student-id', default='IsukaShinji')
    ap.add_argument('--name', default='IsukaShinji')
    args = ap.parse_args()
    src = Path(args.src)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report = {'src': str(src), 'out': str(out), 'runs': {}}
    for run in ('A', 'B'):
        src_file = src / f'run_{run}.xlsx'
        dst_file = out / f'run_{run}.xlsx'
        rows, chars = sanitize(src_file, dst_file)
        report['runs'][f'run_{run}'] = {
            'src': str(src_file), 'dst': str(dst_file),
            'rows_touched': rows, 'replacement_chars_removed': chars,
        }
    shutil.copy2(out / 'run_A.xlsx', out / f'{args.student_id}{args.name}_run1.xlsx')
    shutil.copy2(out / 'run_B.xlsx', out / f'{args.student_id}{args.name}_run2.xlsx')
    shutil.copy2(out / 'run_B.xlsx', out / 'run_B0_linear.xlsx')
    (out / 'sanitize_report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
