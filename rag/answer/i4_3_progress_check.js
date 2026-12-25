#!/usr/bin/env node
'use strict';
const fs = require('fs');
const path = require('path');
const root = '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论';
const html = fs.readFileSync(path.join(root, 'rag/answer/i4_ui/static/index.html'), 'utf8');
const cases = [
  ['dev-003', '中国人民大学高瓴人工智能学院2022年优秀大学生夏令营的申请条件是什么？'],
  ['dev-004', '劳动人事学院2026年学术型硕士复试各专业分别什么时候报到？'],
  ['dev-006', '第二十六届中国专利奖北京地区申报材料的截止时间是什么时候？']
];

function extractFunction(source, name) {
  const plain = source.indexOf('function ' + name);
  const asyncStart = source.lastIndexOf('async function ' + name, plain);
  const start = asyncStart >= 0 ? asyncStart : plain;
  if (start < 0) throw new Error('missing ' + name);
  let depth = 0, opened = false;
  for (let i = start; i < source.length; i += 1) {
    if (source[i] === '{') { depth += 1; opened = true; }
    else if (source[i] === '}') {
      depth -= 1;
      if (opened && depth === 0) return source.slice(start, i + 1);
    }
  }
  throw new Error('unterminated ' + name);
}
const BASE = 'http://127.0.0.1:8767';
function browserFetch(input, init) {
  const url = typeof input === 'string' && input.startsWith('/') ? BASE + input : input;
  return fetch(url, init);
}
const functions = extractFunction(html, 'requestJson') + '\n' + extractFunction(html, 'runAsk');

async function run() {
  const rows = [];
  for (const [qid, query] of cases) {
    const events = [];
    let final = null;
    let started = 0;
    const statusBox = {
      _kind: '', classList: {contains: kind => statusBox._kind === kind}
    };
    const context = {
      window: {setTimeout, clearTimeout},
      fetch: browserFetch, AbortController,
      performance,
      requestJson: null,
      resultsPanel: {hidden: false},
      setBusy() {},
      resetAnswer() {},
      showAnswered(data) { final = {status: data.status, took_ms: data.took_ms}; },
      showRefused(data) { final = {status: data.status, reason: data.reason}; },
      showDegraded(data) { final = {status: data.status, reason: data.reason}; },
      RequestTimeout: class RequestTimeout extends Error {},
      statusBox,
      setStatus(message, kind = '') {
        statusBox._kind = kind;
        events.push({at_ms: Number((performance.now() - started).toFixed(3)),
                     message, kind});
      },
      started: 0,
      encodeURIComponent,
    };
    const vm = require('vm');
    vm.createContext(context);
    vm.runInContext(functions, context);
    started = performance.now();
    context.started = started;
    await context.runAsk(query);
    const first = events.find(event => event.message.startsWith('已检索到'));
    if (!first) throw new Error(qid + ': no two-phase candidate status');
    const candidateCount = Number((first.message.match(/已检索到 (\d+) 条候选/) || [])[1]);
    rows.push({qid, query, events, first_feedback_ms: first.at_ms,
               candidate_count: candidateCount, pass: first.at_ms <= 1000, final});
  }
  const payload = {checked_at: new Date().toISOString(), base: 'http://127.0.0.1:8767',
                   method: 'Node executed the copied page runAsk/requestJson against live 8767',
                   cases: rows, pass: rows.every(row => row.pass)};
  const out = path.join(root, 'rag/answer/i4_3_progress.json');
  fs.writeFileSync(out + '.tmp', JSON.stringify(payload, null, 2));
  fs.renameSync(out + '.tmp', out);
  console.log(JSON.stringify(rows.map(row => ({qid: row.qid, first_feedback_ms: row.first_feedback_ms,
    candidate_count: row.candidate_count, pass: row.pass, final: row.final})), null, 2));
}
run().catch(error => { console.error(error.stack || error); process.exit(1); });
