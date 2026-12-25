#!/usr/bin/env python3
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
TARGET = WORK / 'html'
LOG = WORK / 'logs' / 'html_copy_monitor.log'
JSONL = WORK / 'logs' / 'html_copy_monitor.jsonl'
RESULT = WORK / 'html_copy_verify.json'
SUMMARY = WORK / 'html_copy_verify.md'
EXPECTED_FILES = 631_350
EXPECTED_BYTES = 26_745_344_332
PARENT_PID = 18454
XARGS_PID = 18456
INTERVAL = 180


def log(msg):
    line = f'[{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}] {msg}'
    print(line, flush=True)
    with LOG.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')


def scan_target():
    files = 0
    size = 0
    zero = 0
    for root, _, names in os.walk(TARGET):
        for name in names:
            path = os.path.join(root, name)
            try:
                st = os.stat(path, follow_symlinks=False)
            except FileNotFoundError:
                continue
            files += 1
            size += st.st_size
            if st.st_size == 0:
                zero += 1
    return files, size, zero


def children():
    try:
        out = subprocess.check_output(['pgrep', '-P', str(XARGS_PID)], text=True)
        return len([x for x in out.split() if x])
    except Exception:
        return 0


def proc_alive(pid):
    try:
        cmd = Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\x00', b' ').decode('utf-8', 'replace')
        return bool(cmd.strip())
    except Exception:
        return False


LOG.write_text('', encoding='utf-8')
JSONL.write_text('', encoding='utf-8')
start = time.time()
log(f'monitor_start target={TARGET} expected={EXPECTED_FILES}/{EXPECTED_BYTES}')
last = None
while True:
    files, size, zero = scan_target()
    cp_children = children()
    alive = proc_alive(PARENT_PID)
    row = {
        'ts': datetime.now().isoformat(timespec='seconds'),
        'elapsed_s': round(time.time() - start, 1),
        'files': files,
        'bytes': size,
        'zero_byte': zero,
        'cp_children': cp_children,
        'copy_process_alive': alive,
    }
    with JSONL.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + '\n')
    pct = files / EXPECTED_FILES * 100 if EXPECTED_FILES else 0
    log(f'files={files}/{EXPECTED_FILES} ({pct:.1f}%) bytes={size}/{EXPECTED_BYTES} zero={zero} cp={cp_children} alive={alive}')
    last = row
    complete = files >= EXPECTED_FILES and size >= EXPECTED_BYTES and zero == 0
    if complete:
        status = 'complete'
        break
    if not alive:
        status = 'incomplete_process_gone'
        break
    time.sleep(INTERVAL)

result = dict(last or {})
result.update({
    'status': status,
    'expected_files': EXPECTED_FILES,
    'expected_bytes': EXPECTED_BYTES,
    'file_delta': (last or {}).get('files', 0) - EXPECTED_FILES,
    'byte_delta': (last or {}).get('bytes', 0) - EXPECTED_BYTES,
})
RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
lines = ['# HTML 全量复制验收', '']
lines.append(f'- status: **{status}**')
lines.append(f'- files: {result.get("files")} / {EXPECTED_FILES}')
lines.append(f'- bytes: {result.get("bytes")} / {EXPECTED_BYTES}')
lines.append(f'- zero_byte: {result.get("zero_byte")}')
lines.append(f'- cp_children: {result.get("cp_children")}')
lines.append(f'- 证据: `{RESULT}`、`{JSONL}`')
SUMMARY.write_text('\n'.join(lines) + '\n', encoding='utf-8')
log(f'monitor_done status={status} result={RESULT} summary={SUMMARY}')
