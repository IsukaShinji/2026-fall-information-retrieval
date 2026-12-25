#!/usr/bin/env python3
"""Build E2b-1 blind-kappa samples, HTML tool, and self-test output."""

import json
import os
import random
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path


HOME = Path.home()
WORK = HOME / "search3_work"
PROJECT = Path("/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论")
E1B = WORK / "rag" / "e1" / "e1b_answers.jsonl"
E2A = WORK / "rag" / "e2" / "e2a_answers.jsonl"
RETRY = WORK / "rag" / "e2" / "e2a_011_retry.json"
DEV_Q = WORK / "rag" / "eval" / "queries_dev.jsonl"
TEST_Q = WORK / "rag" / "eval" / "queries_test.jsonl"
OUT = WORK / "rag" / "e2"
ITEMS = OUT / "kappa_items.jsonl"
TOOL = OUT / "label_tool.html"
FAKE = OUT / "kappa_fake_test.json"
REPORT = OUT / "e2b1_report.md"
KAPPA = PROJECT / "rag" / "e2" / "kappa_eval.py"
KAPPA_RUNTIME = OUT / "kappa_eval.py"
SEED = 20261121

sys.path.insert(0, str(WORK / "rag" / "app"))
import server  # noqa: E402


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def write_jsonl(path, rows):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                   encoding="utf-8")
    tmp.replace(path)


def write_json(path, obj):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def citation_map(response):
    return {int(c.get("n")): c for c in (response.get("citations") or [])
            if c.get("n") is not None}


def citation_excerpt(citation, limit=800):
    return (citation.get("text") or "")[:limit]


def build_a(dev, test, retry):
    items = []
    sources = [("dev", "dev", dev), ("test", "test", test)]
    retry_response = (retry.get("retry") or {}).get("response") or {}
    sources.append(("test_retry", "test", [{
        "qid": retry["qid"], "query": retry["query"], "category": retry.get("category"),
        "final_status": (retry.get("retry") or {}).get("status") or "degraded",
        "response": retry_response,
    }]))
    for split, source_name, rows in sources:
        for row in rows:
            response = row.get("response") or {}
            if response.get("status") != "answered":
                continue
            by_n = citation_map(response)
            claims = ((response.get("verification") or {}).get("claims") or [])
            for claim in claims:
                for decision in claim.get("decisions") or []:
                    cit = by_n.get(int(decision.get("citation")))
                    if not cit:
                        continue
                    items.append({
                        "item_id": f"A-{len(items)+1:04d}",
                        "task": "A",
                        "task_name": "citation_support",
                        "qid": row["qid"],
                        "split": split,
                        "source": source_name,
                        "query": row["query"],
                        "claim_id": claim.get("claim_id"),
                        "claim_text": claim.get("text") or "",
                        "cited_n": int(decision.get("citation")),
                        "cited_para_id": cit.get("para_id"),
                        "cited_title": cit.get("title") or "",
                        "cited_text": citation_excerpt(cit),
                        "judge_label": decision.get("label"),
                        "judge_source": decision.get("source"),
                    })
    return items


def build_b(dev, test):
    raw = []
    for split, rows in (("dev", dev), ("test", test)):
        for row in rows:
            if not row.get("answerable"):
                continue
            points = row.get("key_points") or []
            verdicts = ((row.get("judge_coverage") or {}).get("points") or [])
            answer = (row.get("response") or {}).get("answer") or ""
            for index, point in enumerate(points):
                flag = verdicts[index] if index < len(verdicts) else None
                covered = bool(flag) if row.get("final_status") == "answered" and flag is not None else False
                raw.append({
                    "item_id": f"B-src-{len(raw)+1:04d}",
                    "task": "B",
                    "task_name": "key_point_coverage",
                    "qid": row["qid"],
                    "split": split,
                    "query": row["query"],
                    "point_index": index + 1,
                    "key_point_text": point,
                    "answer_text": answer,
                    "system_status": row.get("final_status"),
                    "judge_covered": covered,
                    "judge_label": "covered" if covered else "not_covered",
                })
    keep = sorted(random.Random(SEED).sample(range(len(raw)), 102))
    kept = [raw[index] for index in keep]
    excluded = [raw[index] for index in range(len(raw)) if index not in set(keep)]
    for index, item in enumerate(kept, 1):
        item["item_id"] = f"B-{index:04d}"
    return kept, excluded


def build_c(dev, test):
    items = []
    for split, rows in (("dev", dev), ("test", test)):
        for row in rows:
            response = row.get("response") or {}
            evidence = []
            for cit in (response.get("citations") or [])[:5]:
                evidence.append({
                    "n": cit.get("n"),
                    "title": cit.get("title") or "",
                    "snippet": (cit.get("text") or "")[:180],
                })
            status = row.get("final_status")
            gold = {"answered": "should_answer", "refused": "should_refuse",
                    "degraded": "should_degrade"}.get(status)
            if not gold:
                raise ValueError(f"unknown status for {row['qid']}: {status}")
            items.append({
                "item_id": f"C-{len(items)+1:04d}",
                "task": "C",
                "task_name": "three_state",
                "qid": row["qid"],
                "split": split,
                "query": row["query"],
                "answerable": bool(row.get("answerable")),
                "should_refuse": bool(row.get("should_refuse")),
                "refusal_label": row.get("refusal_label"),
                "system_status": status,
                "answer": response.get("answer"),
                "evidence_summary": evidence,
                "judge_label": gold,
            })
    return items


def build_d_candidates(dev, test, retry):
    candidates = []
    sources = [("dev", "dev", dev), ("test", "test", test)]
    retry_response = (retry.get("retry") or {}).get("response") or {}
    sources.append(("test_retry", "test", [{
        "qid": retry["qid"], "query": retry["query"], "category": retry.get("category"),
        "response": retry_response,
    }]))
    for split, source_name, rows in sources:
        for row in rows:
            response = row.get("response") or {}
            if response.get("status") != "answered":
                continue
            by_n = citation_map(response)
            if not by_n:
                continue
            for claim in ((response.get("verification") or {}).get("claims") or []):
                cited = set(int(n) for n in (claim.get("citation_nums") or []))
                uncited = [n for n in sorted(by_n) if n not in cited]
                if not uncited:
                    continue
                mismatch_n = uncited[len(candidates) % len(uncited)]
                cit = by_n[mismatch_n]
                candidates.append({
                    "split": split,
                    "source": source_name,
                    "qid": row["qid"],
                    "query": row["query"],
                    "claim_id": claim.get("claim_id"),
                    "claim_text": claim.get("text") or "",
                    "original_citation_nums": sorted(cited),
                    "mismatch_n": mismatch_n,
                    "cited_para_id": cit.get("para_id"),
                    "cited_title": cit.get("title") or "",
                    "cited_text": citation_excerpt(cit),
                })
    return candidates


def judge_d_items(items):
    judge_model = (server.LLM_JUDGE_MODEL or server.LLM_MODEL).strip()
    if not judge_model:
        raise RuntimeError("RAG_LLM_JUDGE_MODEL/RAG_LLM_MODEL is not set")
    partial = OUT / ".e2b1_d_judge_partial.json"
    labels = {}
    if partial.exists():
        labels = json.loads(partial.read_text(encoding="utf-8"))
        allowed = {item["item_id"] for item in items}
        labels = {k: v for k, v in labels.items() if k in allowed}
    batch_size = 5
    for start in range(0, len(items), batch_size):
        batch = [item for item in items[start:start + batch_size]
                 if item["item_id"] not in labels]
        if not batch:
            continue
        pairs = []
        for item in batch:
            pairs.append({
                "pair_id": item["item_id"],
                "claim": server.CITATION_RE.sub("", item["claim_text"]).strip(),
                "citation_n": item["mismatch_n"],
                "evidence": "标题：" + item["cited_title"] + "\n内容：" + item["cited_text"],
            })
        last_error = None
        for attempt in (1, 2):
            content, error = server.call_llm(
                server.build_judge_messages(pairs), model=judge_model)
            if error:
                last_error = error
                time.sleep(2)
                continue
            parsed, parse_error = server.parse_judge_output(
                content, {pair["pair_id"] for pair in pairs})
            if parse_error:
                last_error = parse_error
                time.sleep(2)
                continue
            labels.update(parsed)
            last_error = None
            break
        if last_error:
            raise RuntimeError(
                f"D judge batch {start//batch_size+1} failed: {last_error}; "
                "completed batches are in .e2b1_d_judge_partial.json")
        write_json(partial, labels)
    if len(labels) != len(items):
        raise RuntimeError(f"D judge coverage {len(labels)}/{len(items)}")
    for item in items:
        item["judge_label"] = labels[item["item_id"]]
    return judge_model


def build_d(dev, test, retry):
    candidates = build_d_candidates(dev, test, retry)
    if len(candidates) < 50:
        raise RuntimeError(f"only {len(candidates)} mismatch candidates; need 50")
    chosen = sorted(random.Random(SEED).sample(range(len(candidates)), 50))
    items = []
    for index in chosen:
        c = candidates[index]
        items.append({
            "item_id": f"D-{len(items)+1:04d}",
            "task": "D",
            "task_name": "mismatch_citation",
            "qid": c["qid"],
            "split": c["split"],
            "source": c["source"],
            "query": c["query"],
            "claim_id": c["claim_id"],
            "claim_text": c["claim_text"],
            "original_citation_nums": c["original_citation_nums"],
            "mismatch_n": c["mismatch_n"],
            "cited_para_id": c["cited_para_id"],
            "cited_title": c["cited_title"],
            "cited_text": c["cited_text"],
            "mismatch_of": f"{c['qid']}:{c['claim_id']}",
            "judge_label": None,
        })
    judge_model = judge_d_items(items)
    return items, judge_model


HTML_TEMPLATE = r'''<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>E2b 盲标工具</title>
<style>
:root{--bg:#f6f7fb;--card:#fff;--ink:#172033;--muted:#63708a;--accent:#2457d6;--line:#dbe2f0;--good:#0f7b57;--warn:#9a5b16}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:2;background:#fff;border-bottom:1px solid var(--line);padding:12px 18px;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
h1{font-size:17px;margin:0 10px 0 0}.muted{color:var(--muted)}.grow{flex:1}.badge{background:#eef3ff;color:#24478f;padding:3px 8px;border-radius:999px;font-size:12px}
main{max-width:1120px;margin:20px auto;padding:0 18px}.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;box-shadow:0 6px 24px rgba(20,35,70,.06)}
.task{font-size:13px;color:var(--accent);font-weight:700;letter-spacing:.04em}.qid{color:var(--muted);font-size:13px}.field{margin:14px 0}.label{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;margin-bottom:4px}.box{background:#f8faff;border:1px solid #e4eaf7;border-radius:10px;padding:12px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:42vh;overflow:auto}.answer{border-left:4px solid var(--accent)}
.buttons{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}button{border:1px solid var(--line);background:#fff;border-radius:9px;padding:9px 12px;cursor:pointer;font:inherit}button:hover{border-color:#9eb2e8}button.primary{background:var(--accent);border-color:var(--accent);color:#fff}button.choice{min-width:145px;text-align:left}button.choice:hover{background:#f2f6ff}
.truth{margin-top:14px;padding:10px 12px;border-radius:10px;background:#effaf5;color:var(--good);display:none}.truth.show{display:block}.truth .warn{color:var(--warn)}.footer{display:flex;justify-content:space-between;gap:12px;align-items:center;margin-top:16px;flex-wrap:wrap}.progress{font-size:13px;color:var(--muted)}.small{font-size:12px;color:var(--muted)}kbd{background:#eef1f7;border:1px solid #d4dbea;border-bottom-width:2px;border-radius:4px;padding:0 4px;font-size:12px}
</style>
<header><h1>E2b 盲标</h1><span class="badge" id="mode">机器标签默认隐藏</span><span class="grow"></span><label class="small">任务 <select id="filter"><option value="ALL">全部</option><option value="A">A 引用支持</option><option value="B">B 要点覆盖</option><option value="C">C 三态</option><option value="D">D 错配引用</option></select></label><button id="export">导出 kappa_labels.json</button></header>
<main><section class="card" id="card"></section><section class="footer"><div class="progress" id="progress"></div><div class="small">快捷键 <kbd>1</kbd>–<kbd>4</kbd>；<kbd>←</kbd>/<kbd>→</kbd> 切题</div></section></main>
<script id="items-data" type="application/json">__ITEMS_JSON__</script>
<script>
const ITEMS = JSON.parse(document.getElementById('items-data').textContent);
const TASK_NAMES = {A:'引用支持', B:'要点覆盖', C:'三态判定', D:'错配引用'};
const LABELS = {A:['support','partial','contradict','unrelated'], B:['covered','not_covered'], C:['should_answer','should_refuse','should_degrade'], D:['support','partial','contradict','unrelated']};
const LABEL_TEXT = {support:'support（直接支持）', partial:'partial（部分支持）', contradict:'contradict（矛盾）', unrelated:'unrelated（无关/不足）', covered:'covered（已覆盖）', not_covered:'not_covered（未覆盖）', should_answer:'should_answer（应回答）', should_refuse:'should_refuse（应拒答）', should_degrade:'should_degrade（应降级）'};
const STORAGE = 'e2b_kappa_labels_v1';
let labels = {};
try { labels = JSON.parse(localStorage.getItem(STORAGE) || '{}') || {}; } catch(e) { labels = {}; }
let filter = 'ALL'; let current = 0;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const filtered = () => filter === 'ALL' ? ITEMS : ITEMS.filter(x => x.task === filter);
function save() { localStorage.setItem(STORAGE, JSON.stringify(labels)); }
function labelFor(item) { return item.task === 'C' ? 'system_status' : 'judge_label'; }
function render() {
  const list = filtered();
  if (!list.length) { document.getElementById('card').innerHTML = '<p>当前筛选无样本。</p>'; return; }
  current = Math.max(0, Math.min(current, list.length - 1));
  const item = list[current];
  const chosen = labels[item.item_id];
  const allowed = LABELS[item.task];
  let body = '';
  if (item.task === 'A' || item.task === 'D') {
    body = `<div class="field"><div class="label">问题</div><div class="box">${esc(item.query)}</div></div>
      <div class="field"><div class="label">claim</div><div class="box">${esc(item.claim_text)}</div></div>
      <div class="field"><div class="label">被引段落${item.task === 'D' ? '（错配）' : ''}</div><div class="box">${esc(item.cited_title)}\n\n${esc(item.cited_text)}</div></div>`;
  } else if (item.task === 'B') {
    body = `<div class="field"><div class="label">问题</div><div class="box">${esc(item.query)}</div></div>
      <div class="field"><div class="label">要点</div><div class="box">${esc(item.key_point_text)}</div></div>
      <div class="field"><div class="label">答案</div><div class="box answer">${esc(item.answer_text || '（无答案）')}</div></div>`;
  } else {
    const ev = (item.evidence_summary || []).map(e => `${e.n}. ${e.title}\n${e.snippet}`).join('\n\n');
    body = `<div class="field"><div class="label">问题</div><div class="box">${esc(item.query)}</div></div>
      <div class="field"><div class="label">系统状态 / 答案</div><div class="box answer">${esc(item.system_status)}\n\n${esc(item.answer || '（无答案）')}</div></div>
      <div class="field"><div class="label">证据摘要</div><div class="box">${esc(ev || '（无证据）')}</div></div>`;
  }
  const buttons = allowed.map((lab, i) => `<button class="choice" data-label="${lab}"><kbd>${i+1}</kbd> ${esc(LABEL_TEXT[lab])}</button>`).join('');
  const truth = chosen ? `<div class="truth show"><b>机器标签：</b>${esc(LABEL_TEXT[item.judge_label])}<br><span class="small">人工标签：${esc(LABEL_TEXT[chosen.label])}${chosen.label === item.judge_label ? ' · 一致' : ' · 分歧'}</span></div>` : '<div class="truth" id="truth"><b>机器标签：</b>标注后显示</div>';
  document.getElementById('card').innerHTML = `<div class="task">${item.task} · ${TASK_NAMES[item.task]}</div><div class="qid">${esc(item.qid)} · ${esc(item.split)} · ${esc(item.item_id)}</div>${body}
    <div class="buttons">${buttons}</div>${truth}
    <div class="buttons"><button id="prev">← 上一题</button><button id="next" class="primary">下一题 →</button><button id="jump">跳到未标</button></div>`;
  document.querySelectorAll('button[data-label]').forEach(btn => btn.addEventListener('click', () => setLabel(item, btn.dataset.label)));
  document.getElementById('prev').onclick = () => { current = Math.max(0, current - 1); render(); };
  document.getElementById('next').onclick = () => { current = Math.min(list.length - 1, current + 1); render(); };
  document.getElementById('jump').onclick = () => { const idx = list.findIndex(x => !labels[x.item_id]); if (idx >= 0) current = idx; render(); };
  const total = ITEMS.length, done = ITEMS.filter(x => labels[x.item_id]).length;
  document.getElementById('progress').textContent = `当前 ${current+1}/${list.length} · 已标 ${done}/${total} · 当前筛选 ${list.length}`;
  const t = document.getElementById('truth'); if (t && chosen) t.classList.add('show');
}
function setLabel(item, label) {
  if (!LABELS[item.task].includes(label)) return;
  labels[item.item_id] = {label, ts:new Date().toISOString()};
  save(); render();
}
document.getElementById('filter').onchange = e => { filter = e.target.value; current = 0; render(); };
document.getElementById('export').onclick = () => {
  const rows = ITEMS.filter(x => labels[x.item_id]).map(x => ({item_id:x.item_id, label:labels[x.item_id].label, ts:labels[x.item_id].ts}));
  const blob = new Blob([JSON.stringify(rows, null, 2)], {type:'application/json'});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'kappa_labels.json'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
document.addEventListener('keydown', e => {
  if (e.target && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
  const list = filtered(); if (!list.length) return; const item = list[current];
  if (['1','2','3','4'].includes(e.key)) { const idx = Number(e.key)-1; if (LABELS[item.task][idx]) { e.preventDefault(); setLabel(item, LABELS[item.task][idx]); } }
  if (e.key === 'ArrowRight' || e.key === 'Enter') { e.preventDefault(); current = Math.min(list.length-1, current+1); render(); }
  if (e.key === 'ArrowLeft') { e.preventDefault(); current = Math.max(0, current-1); render(); }
});
render();
</script>
</html>'''


def build_tool(items):
    payload = json.dumps(items, ensure_ascii=False).replace('</', '<\\/')
    html = HTML_TEMPLATE.replace('__ITEMS_JSON__', payload)
    if '<script src=' in html.lower() or '<link rel=' in html.lower():
        raise RuntimeError('tool unexpectedly contains external CDN reference')
    tmp = TOOL.with_suffix('.html.tmp')
    tmp.write_text(html, encoding='utf-8')
    tmp.replace(TOOL)


def make_fake_labels(items):
    allowed = {
        "A": ["support", "partial", "contradict", "unrelated"],
        "B": ["covered", "not_covered"],
        "C": ["should_answer", "should_refuse", "should_degrade"],
        "D": ["support", "partial", "contradict", "unrelated"],
    }
    rows = []
    for index, item in enumerate(items):
        truth = item["judge_label"]
        label = truth
        if index % 11 == 0:
            choices = [x for x in allowed[item["task"]] if x != truth]
            label = choices[index % len(choices)]
        rows.append({"item_id": item["item_id"], "label": label,
                     "ts": "2026-11-21T00:00:00+00:00"})
    return rows


def run_fake_test(items):
    shutil.copy2(KAPPA, KAPPA_RUNTIME)
    fake_labels = OUT / ".kappa_fake_labels.json"
    fake_result = OUT / ".kappa_fake_results.json"
    fake_csv = OUT / ".kappa_fake_disagreements.csv"
    write_json(fake_labels, make_fake_labels(items))
    try:
        proc = subprocess.run([
            sys.executable, str(KAPPA_RUNTIME), "--items", str(ITEMS),
            "--labels", str(fake_labels), "--out", str(fake_result),
            "--disagreements", str(fake_csv),
        ], text=True, capture_output=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError("kappa fake test failed: " + proc.stderr[-1000:])
        result = json.loads(fake_result.read_text(encoding="utf-8"))
        if result["disagreement_count"] <= 0:
            raise RuntimeError("kappa fake test produced no disagreements")
        payload = {
            "fake": True,
            "items": result["n_items"],
            "labels": result["n_labels"],
            "task_distribution": result["task_distribution"],
            "disagreement_count": result["disagreement_count"],
            "results": result,
            "command": "python kappa_eval.py --items kappa_items.jsonl --labels <fake> --out <json> --disagreements <csv>",
        }
        write_json(FAKE, payload)
        return payload
    finally:
        for path in (fake_labels, fake_result, fake_csv):
            if path.exists():
                path.unlink()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    dev = load_jsonl(E1B)
    test = load_jsonl(E2A)
    retry = json.loads(RETRY.read_text(encoding="utf-8"))
    dev_q = {row["qid"]: row for row in load_jsonl(DEV_Q)}
    test_q = {row["qid"]: row for row in load_jsonl(TEST_Q)}
    for row in dev:
        assert row["query"] == dev_q[row["qid"]]["query"]
    for row in test:
        assert row["query"] == test_q[row["qid"]]["query"]

    a = build_a(dev, test, retry)
    b, b_excluded = build_b(dev, test)
    c = build_c(dev, test)
    d, judge_model = build_d(dev, test, retry)
    items = a + b + c + d
    if len(items) != 300:
        raise RuntimeError(f"expected 300 items, got {len(items)}")
    if len(a) != 100 or len(b) != 102 or len(c) != 48 or len(d) != 50:
        raise RuntimeError(f"unexpected distribution: A={len(a)} B={len(b)} C={len(c)} D={len(d)}")
    if not any(row["qid"] == "test-011" and row["system_status"] == "degraded" for row in c):
        raise RuntimeError("C sample is missing the real degraded test-011 row")
    if any(row["judge_label"] is None for row in items):
        raise RuntimeError("some items lack judge_label")
    write_jsonl(ITEMS, items)
    build_tool(items)
    fake = run_fake_test(items)

    d_distribution = Counter(row["judge_label"] for row in d)
    ad_positive = (sum(row["judge_label"] == "support" for row in a)
                   + sum(row["judge_label"] == "support" for row in d))
    ad_negative = len(a) + len(d) - ad_positive
    report_lines = [
        "# E2b-1 抽样与工具（2026-11-21）",
        f"- 总量 {len(items)}：A={len(a)}、B={len(b)}、C={len(c)}、D={len(d)}；B 从 103 点用 seed={SEED} 随机抽减 1 点，排除 `{b_excluded[0]['qid']}` point {b_excluded[0]['point_index']}。",
        f"- A：dev 51 + test 44 + test-011 重试 5 = {len(a)}；judge 标签分布 `{dict(Counter(row['judge_label'] for row in a))}`。",
        f"- B：dev 54 + test 49 = 103，抽减后 {len(b)}；covered={sum(row['judge_label']=='covered' for row in b)}，not_covered={sum(row['judge_label']=='not_covered' for row in b)}。",
        f"- C：dev 24 + test 24 = {len(c)}；包含 test-011 原始 degraded；三态分布 `{dict(Counter(row['judge_label'] for row in c))}`。",
        f"- D：{len(d)} 条错配引用，同一答案 top-5 内未被该 claim 引用的段落；v4-pro 重判分布 `{dict(d_distribution)}`。",
        "- D 生产：首轮 10 条/批在第 2 批超时；改为 5 条/批并持久化已完成批次，判据/prompt 未改，50/50 完成。",
        f"- 平衡口径：A+D 合并，judge 正面/负面 = {ad_positive}/{ad_negative}（{ad_positive/ad_negative:.2f}:1）；人工标注后的正负比由 `kappa_eval.py` 报。",
        "- 盲标工具：单文件 `label_tool.html`，数据内联、无 CDN；机器标签默认隐藏，人工选择后才显示；支持 1–4、前后切题、localStorage 续标、导出 `kappa_labels.json`。",
        f"- κ 工具：`kappa_eval.py` 严格校验缺标/重复/未知标签；按 A/B/C/D 分组，A+D 额外二元 support κ；假标签自测分歧 {fake['disagreement_count']}/{len(items)}。",
        "- 自测：`kappa_fake_test.json` 已生成；A/B/C/D 均有数，平衡口径有正负比；工具静态检查无外部资源引用。",
        "- 未重跑 /ask，未改索引/scorer/prompt；所有生成均来自既有 JSONL 与 test-011 重试响应。",
        "- 人工标注：约 250–300 项，建议分两次；工具可中断续标；`kappa_labels.json` 导出后再跑 `kappa_eval.py`。",
        "- 已知限制：A+D 约 2:1 而非 1:1；B 抽减 1 点是总量上限 300 的约束；工具 file:// 导出需人工在浏览器点击验证。",
    ]
    REPORT.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "items": len(items),
        "distribution": {"A": len(a), "B": len(b), "C": len(c), "D": len(d)},
        "d_judge_model": judge_model,
        "d_distribution": dict(d_distribution),
        "fake_disagreements": fake["disagreement_count"],
        "outputs": [str(ITEMS), str(TOOL), str(KAPPA_RUNTIME), str(FAKE), str(REPORT)],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
