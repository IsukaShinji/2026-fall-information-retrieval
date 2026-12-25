#!/usr/bin/env python3
"""I4.5: start the demo from README, verify three queries, then stop it."""
import json, os, re, select, signal, subprocess, time
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen
from urllib.error import HTTPError

ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
ANSWER = ROOT/'rag/answer'
SCRIPT = ROOT/'rag/answer/i4_ui/run_demo.sh'
BASE = 'http://127.0.0.1:8767'
QUERIES = {
    'attachment': '高礼研究院金融科技双学位实验班2024年招生简章',
    'highlight': '劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？',
    'progress': '中国人民大学高瓴人工智能学院2022年优秀大学生夏令营的申请条件是什么？',
}


def get_json(path, timeout=240):
    started = time.perf_counter()
    with urlopen(BASE + path, timeout=timeout) as response:
        body = json.loads(response.read().decode('utf-8'))
        return response.status, body, round((time.perf_counter()-started)*1000, 3)


def main():
    if subprocess.run(['bash', '-c', "ss -ltn | grep -qE ':8767'"], capture_output=True).returncode == 0:
        raise SystemExit('8767 busy before demo start')
    started_at = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    process = subprocess.Popen(['bash', str(SCRIPT)], cwd=ROOT, text=False,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               bufsize=0, start_new_session=True)
    lines = []
    startup_ms = None
    try:
        deadline = time.time() + 15
        pending = b''
        while time.time() < deadline:
            ready, _, _ = select.select([process.stdout], [], [], 0.2)
            if not ready:
                continue
            chunk = os.read(process.stdout.fileno(), 4096)
            if not chunk:
                break
            pending += chunk
            while b'\n' in pending:
                raw, pending = pending.split(b'\n', 1)
                line = raw.decode('utf-8', errors='replace').rstrip('\r')
                lines.append(line)
                match = re.search(r'启动到可访问：(\d+) ms', line)
                if match:
                    startup_ms = int(match.group(1))
            if startup_ms is not None:
                break
        if startup_ms is None:
            raise RuntimeError('demo did not become ready: ' + '\n'.join(lines))
        responses = {}
        status, body, elapsed = get_json('/search?top=10&q=' + quote(QUERIES['attachment']))
        attachment_pages = []
        for row in body.get('results') or []:
            sha1 = row.get('sha1')
            if not sha1:
                continue
            astatus, abody, _ = get_json('/attachments?sha1=' + quote(sha1), 15)
            if astatus == 200 and abody.get('count', 0) > 0:
                attachment_pages.append({'sha1': sha1, 'count': abody['count'],
                                         'first_title': abody['attachments'][0].get('title')})
                break
        responses['attachment'] = {'http_status': status, 'elapsed_ms': elapsed,
                                   'result_count': len(body.get('results') or []),
                                   'attachment_pages': attachment_pages}
        for name in ('highlight', 'progress'):
            status, body, elapsed = get_json('/ask?q=' + quote(QUERIES[name]))
            responses[name] = {'http_status': status, 'elapsed_ms': elapsed,
                               'response_status': body.get('status'),
                               'citation_count': len(body.get('citations') or []),
                               'took_ms': body.get('took_ms')}
        result = {
            'started_at': started_at,
            'finished_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
            'script': str(SCRIPT.relative_to(ROOT)),
            'startup_ms': startup_ms,
            'startup_le_10s': startup_ms <= 10000,
            'stdout': lines,
            'queries': QUERIES,
            'responses': responses,
            'all_http_200': all(row['http_status'] == 200 for row in responses.values()),
            'attachment_nonempty': bool(attachment_pages),
        }
        result['pass'] = result['startup_le_10s'] and result['all_http_200'] and result['attachment_nonempty']
        out = ANSWER/'i4_5_demo_check.json'
        tmp = out.with_name(out.name + '.tmp')
        tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(tmp, out)
        print(json.dumps({key: result[key] for key in ('startup_ms', 'startup_le_10s',
                          'all_http_200', 'attachment_nonempty', 'pass')}, ensure_ascii=False))
    finally:
        try:
            os.killpg(process.pid, signal.SIGINT)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)


if __name__ == '__main__':
    main()
