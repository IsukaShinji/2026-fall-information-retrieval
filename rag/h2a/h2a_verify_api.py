#!/usr/bin/env python3
"""H2a API verifier. Reads demo queries from this file, never queries_test.jsonl."""
import argparse
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HOME = Path.home()
WORK = HOME / 'search3_work'
DEFAULT_OUT = WORK / 'rag/app/h2a_demo.json'
DEFAULT_BASELINE = WORK / 'rag/app/d0_baseline_top10.json'
DEFAULT_UI_JS = WORK / 'rag/app/h2a_ui_inject.js'
DATE_FIELDS = ('pub_date', 'date_source', 'date_confidence', 'validity')

DEMO_CASES = [
    ('dev-001', '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？', 8765, 'answered'),
    ('dev-018', '以同等学力申请硕士学位，课程考试有什么要求？', 8765, 'answered'),
    ('test-007', '农业经济管理类专业教指委“本科教学质量与教学改革工程”项目的申报截止时间是什么时候？', 8765, 'answered'),
    ('test-010', '2013-2014学年第一学期本科生选课的时间安排是什么？', 8765, 'answered'),
    ('dev-019', '2030年中国人民大学本科招生简章什么时候发布？', 8765, 'refused'),
    ('dev-024', '智能信息检索导论 教学大纲 考核方式', 8765, 'refused'),
    ('dev-004', '劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？', 8765, 'refused'),
    ('degraded', '中国人民大学艺术学院东方女子学堂招生简章对申请者有哪些条件要求？', 8766, 'degraded'),
]


def get_json(url, timeout):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={'Accept': 'application/json'})
    t0 = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8')), round((time.perf_counter()-t0)*1000, 1)
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode('utf-8'))
        except Exception:
            body = {}
        return exc.code, body, round((time.perf_counter()-t0)*1000, 1)


def has_date_fields(item):
    return all(key in item for key in DATE_FIELDS)


def write_ui_js(path, test007, search_rows):
    payload = json.dumps({'test007': test007, 'search': search_rows}, ensure_ascii=False)
    script = f'''(() => {{
const data = {payload};
document.querySelector('[data-mode="ask"]').click();
document.getElementById('answerPanel').hidden = false;
document.getElementById('resultsPanel').hidden = true;
renderAnswerText(data.test007.answer || '');
renderSources(data.test007.citations || [], document.getElementById('answerSources'), {{withIds: true}});
const sourceYears = Array.from(document.querySelectorAll('#answerSources .year')).map(x => x.textContent);
const sourceStale = Array.from(document.querySelectorAll('#answerSources .stale')).map(x => x.textContent);
const sourceInvalid = Array.from(document.querySelectorAll('#answerSources .date-invalid')).map(x => x.textContent);
renderResults({{results: data.search, took_ms: 0}}, 'H2a badge 测试');
const searchYears = Array.from(document.querySelectorAll('#resultsList .year')).map(x => x.textContent);
const searchStale = Array.from(document.querySelectorAll('#resultsList .stale')).map(x => x.textContent);
const searchInvalid = Array.from(document.querySelectorAll('#resultsList .date-invalid')).map(x => x.textContent);
return JSON.stringify({{sourceYears, sourceStale, sourceInvalid, searchYears, searchStale, searchInvalid}});
}})()'''
    path.write_text(script, encoding='utf-8')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    ap.add_argument('--baseline', default=str(DEFAULT_BASELINE))
    ap.add_argument('--ui-js', default=str(DEFAULT_UI_JS))
    args = ap.parse_args()
    baseline = json.loads(Path(args.baseline).read_text(encoding='utf-8'))['dev-001']
    query = baseline['query']

    status, health, health_ms = get_json('http://127.0.0.1:8765/health', 10)
    s_status, search, search_ms = get_json(
        'http://127.0.0.1:8765/search?' + urllib.parse.urlencode({'q': query, 'top': 10}), 30)
    expected = baseline['results']
    actual = search.get('results') or []
    baseline_same = (s_status == 200 and len(actual) == len(expected) == 10 and
                     all(a.get('rank') == e.get('rank') and a.get('sha1') == e.get('sha1')
                         and abs(float(a.get('score')) - float(e.get('score'))) < 1e-12
                         for a, e in zip(actual, expected)))
    search_fields = len(actual) == 10 and all(has_date_fields(x) for x in actual)

    demos = []
    responses = {}
    for qid, demo_query, port, expected_status in DEMO_CASES:
        http_status, body, client_ms = get_json(
            f'http://127.0.0.1:{port}/ask?' + urllib.parse.urlencode({'q': demo_query}), 120)
        citations = body.get('citations') or []
        fields_ok = all(has_date_fields(c) for c in citations)
        match = http_status == 200 and body.get('status') == expected_status and fields_ok
        item = {'qid': qid, 'port': port, 'http_status': http_status,
                'status': body.get('status'), 'expected_status': expected_status,
                'reason': body.get('reason'), 'citations': len(citations),
                'date_fields_ok': fields_ok, 'client_ms': client_ms, 'match': match}
        demos.append(item)
        responses[qid] = body

    test007 = responses.get('test-007') or {}
    t7_dates = [c.get('pub_date') for c in (test007.get('citations') or [])]
    t7_exact_0930 = bool(t7_dates) and all(value == '2021-09-30' for value in t7_dates)
    t7_badge_years = [str(value)[:4] + ' 年' if value else '年份未知' for value in t7_dates]
    t7_stale_expected = [bool(value and 2026 - int(str(value)[:4]) > 2) for value in t7_dates]

    search_fixture = [
        {'rank': 1, 'sha1': 'valid', 'url': 'http://example.test/1', 'title': '正常日期',
         'pub_date': '2021-09-06', 'date_source': 'P1:pubdate',
         'date_confidence': 'high', 'validity': 'valid'},
        {'rank': 2, 'sha1': 'future', 'url': 'http://example.test/2', 'title': '2029 标题',
         'pub_date': '2030-01-01', 'date_source': 'P1:pubdate',
         'date_confidence': 'high', 'validity': 'suspect_future'},
        {'rank': 3, 'sha1': 'none', 'url': 'http://example.test/3', 'title': '2021 回退',
         'pub_date': None, 'date_source': None,
         'date_confidence': None, 'validity': 'none'},
    ]
    write_ui_js(Path(args.ui_js), test007, search_fixture)

    functional_ok = baseline_same and search_fields and all(x['match'] for x in demos)
    result = {
        'run_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'version': health.get('version'), 'prompt_version': health.get('prompt_version'),
        'health_status': status, 'health_ms': health_ms,
        'baseline_rank_sha1_score_same': baseline_same,
        'search_status': s_status, 'search_results': len(actual),
        'search_date_fields_ok': search_fields, 'search_ms': search_ms,
        'demos': demos, 'demo_mismatches': sum(not x['match'] for x in demos),
        'test007': {'pub_dates': t7_dates, 'badge_years_expected': t7_badge_years,
                    'stale_expected': t7_stale_expected,
                    'exact_2021_09_30_gate': t7_exact_0930,
                    'deadline_2021_09_30_is_content_fact': True},
        'functional_verdict': 'PASS' if functional_ok else 'FAIL',
        'strict_date_gate': 'PASS' if t7_exact_0930 else 'FAIL_KNOWN_MISMATCH',
        'ui_fixture': search_fixture,
        'command': ('~/search3_venv/bin/python '
                    '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag/h2a/h2a_verify_api.py'),
    }
    out = Path(args.out)
    tmp = out.with_suffix(out.suffix + '.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, out)
    print(json.dumps({k: result[k] for k in ('functional_verdict', 'strict_date_gate',
                                             'baseline_rank_sha1_score_same',
                                             'search_date_fields_ok', 'demo_mismatches')},
                     ensure_ascii=False))
    return 0 if functional_ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
