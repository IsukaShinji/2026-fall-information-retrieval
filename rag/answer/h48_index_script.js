
const $ = selector => document.querySelector(selector);
const form = $('#queryForm');
const input = $('#queryInput');
const submitButton = $('#submitButton');
const statusBox = $('#status');
const shortAskHint = $('#shortAskHint');
const pageTitle = $('#pageTitle');
const pageSubtitle = $('#pageSubtitle');
const answerPanel = $('#answerPanel');
const answerHeading = $('#answerHeading');
const answerMeta = $('#answerMeta');
const answerLabel = $('#answerLabel');
const answerText = $('#answerText');
const answerSources = $('#answerSources');
const refusedSearch = $('#refusedSearch');
const resultsPanel = $('#resultsPanel');
const resultsHeading = $('#resultsHeading');
const resultsMeta = $('#resultsMeta');
const resultsList = $('#resultsList');
const modeButtons = Array.from(document.querySelectorAll('.mode'));

let mode = 'search';
let busy = false;

const ASK_QUESTION_RE = /[？?吗呢怎么如何什么哪谁几]/;
const SHORT_ASK_MAX_CHARS = 12;

function updateShortAskHint() {
  const compact = input.value.replace(/\s+/g, '');
  const hasWord = /[A-Za-z0-9\u3400-\u9fff]/.test(compact);
  const hasQuestionCue = ASK_QUESTION_RE.test(compact);
  shortAskHint.hidden = !(mode === 'ask' && hasWord && !hasQuestionCue && compact.length <= SHORT_ASK_MAX_CHARS);
}

class RequestTimeout extends Error {}

function setStatus(message, kind = '', visible = true) {
  statusBox.textContent = message;
  statusBox.className = 'status' + (kind ? ' ' + kind : '');
  statusBox.hidden = !visible;
}

function setBusy(next) {
  busy = next;
  submitButton.disabled = next;
  submitButton.textContent = next ? '处理中…' : (mode === 'ask' ? '提问' : '搜索');
  modeButtons.forEach(button => { button.disabled = next; });
  form.setAttribute('aria-busy', String(next));
}

function setMode(next) {
  mode = next === 'ask' ? 'ask' : 'search';
  modeButtons.forEach(button => {
    button.setAttribute('aria-selected', String(button.dataset.mode === mode));
  });
  const asking = mode === 'ask';
  input.placeholder = asking
    ? '例如：艺术学院推免生的报名方式是什么？'
    : '例如：艺术学院推免生报名方式';
  submitButton.textContent = asking ? '提问' : '搜索';
  pageTitle.textContent = asking ? '让每个结论都能回到原文' : '先找到网页，再核对原文';
  pageSubtitle.textContent = asking
    ? '检索证据后生成带编号引用的回答；最长约 100 秒，证据不足时会明确拒答。'
    : '输入关键词检索校内通知、招生、培养方案与规章制度。';
  updateShortAskHint();
  if (!asking) {
    answerPanel.hidden = true;
  } else {
    resultsPanel.hidden = true;
  }
}

function safeUrl(raw) {
  try {
    const url = new URL(raw, location.href);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : '#';
  } catch (_) {
    return '#';
  }
}

function maxYear(item, includeText = false) {
  const base = String((item.title || '') + ' ' + (item.url || ''));
  const haystack = includeText ? base + ' ' + String(item.text || '') : base;
  const matches = haystack.match(/(?<!\d)(20(?:0\d|1\d|2[0-6]))(?!\d)/g) || [];
  const years = matches.map(Number);
  return years.length ? Math.max(...years) : null;
}

function publicationYear(item, includeText = false) {
  const date = String(item.pub_date || '');
  if (item.validity === 'valid' && /^\d{4}-\d{2}(?:-\d{2})?$/.test(date)) {
    return Number(date.slice(0, 4));
  }
  return maxYear(item, includeText);
}

function dateBadge(item, className = '', includeText = false) {
  const badge = document.createElement('span');
  badge.className = 'badge year ' + className;
  if (item.validity === 'suspect_future') {
    badge.className = 'badge year date-invalid ' + className;
    badge.textContent = '日期异常';
    return badge;
  }
  const year = publicationYear(item, includeText);
  badge.textContent = year ? year + ' 年' : '年份未知';
  return badge;
}

const CURRENT_YEAR = 2026;
const STALE_AFTER_YEARS = 2;

function staleBadge(item) {
  if (item.validity === 'suspect_future') return null;
  const year = publicationYear(item, true);
  if (!year) return null;
  const age = CURRENT_YEAR - year;
  if (age <= STALE_AFTER_YEARS) return null;
  const badge = document.createElement('span');
  badge.className = 'badge stale';
  badge.textContent = '信息为 ' + age + ' 年前，可能已过期';
  return badge;
}

function pagerankText(value) {
  const number = Number(value || 0);
  if (!number) return 'PR 0';
  return number >= 0.001 ? 'PR ' + number.toFixed(5) : 'PR ' + number.toExponential(2);
}

function linkTitle(item, className = '', usePage = false) {
  const link = document.createElement('a');
  link.className = className;
  link.href = usePage && item.sha1
    ? '/page?sha1=' + encodeURIComponent(item.sha1)
    : safeUrl(item.url || '');
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  link.textContent = item.title || '无标题';
  return link;
}

function urlLine(url) {
  const line = document.createElement('div');
  line.className = 'url-line';
  line.textContent = url || '';
  return line;
}

function renderResults(payload, label = '搜索结果') {
  const rows = Array.isArray(payload.results) ? payload.results : [];
  resultsPanel.hidden = false;
  resultsHeading.textContent = label;
  resultsMeta.textContent = rows.length + ' 条 · ' + Math.round(Number(payload.took_ms || 0)) + ' ms';
  resultsList.replaceChildren();
  if (!rows.length) {
    const empty = document.createElement('div');
    empty.className = 'empty';
    empty.textContent = '没有找到匹配网页。可以缩短关键词或换一种说法。';
    resultsList.append(empty);
    return;
  }
  const fragment = document.createDocumentFragment();
  rows.forEach(item => {
    const card = document.createElement('article');
    card.className = 'result-card';
    card.id = 'result-' + item.rank;

    const rank = document.createElement('div');
    rank.className = 'rank';
    rank.textContent = '#' + item.rank;

    const body = document.createElement('div');
    const title = document.createElement('h3');
    title.className = 'result-title';
    title.append(linkTitle(item, '', true));
    body.append(title, urlLine(item.url));

    const snippet = document.createElement('p');
    snippet.className = 'snippet';
    snippet.textContent = item.snippet || '暂无摘要';
    body.append(snippet);

    const meta = document.createElement('div');
    meta.className = 'meta';
    const pr = document.createElement('span');
    pr.className = 'badge';
    pr.textContent = pagerankText(item.pagerank);
    meta.append(pr, dateBadge(item));
    const stale = staleBadge(item);
    if (stale) meta.append(stale);
    body.append(meta);

    const footer = document.createElement('div');
    footer.className = 'source-footer';
    if (item.sha1) {
      const archive = document.createElement('a');
      archive.className = 'archive-link';
      archive.href = '/archive?sha1=' + encodeURIComponent(item.sha1);
      archive.target = '_blank';
      archive.rel = 'noopener noreferrer';
      archive.textContent = '本地存档';
      footer.append(archive);
    }
    body.append(footer);

    card.append(rank, body);
    fragment.append(card);
  });
  resultsList.append(fragment);
}

function renderSources(citations, container, {withIds = false, citedNums = null} = {}) {
  const rows = Array.isArray(citations) ? citations : [];
  container.replaceChildren();
  if (!rows.length) {
    const empty = document.createElement('div');
    empty.className = 'empty';
    empty.textContent = '没有可用证据。';
    container.append(empty);
    return;
  }
  const makeCard = item => {
    const card = document.createElement('article');
    card.className = 'source-card';
    if (withIds) card.id = 'source-' + item.n;

    const head = document.createElement('div');
    head.className = 'source-head';
    const number = document.createElement('span');
    number.className = 'cite-no';
    number.textContent = '[' + item.n + ']';
    const titleWrap = document.createElement('div');
    titleWrap.append(linkTitle(item, 'source-title', true), urlLine(item.url));
    head.append(number, titleWrap);

    const meta = document.createElement('div');
    meta.className = 'meta';
    meta.append(dateBadge(item, '', true));
    const stale = staleBadge(item);
    if (stale) meta.append(stale);

    const excerpt = document.createElement('p');
    excerpt.className = 'excerpt';
    excerpt.textContent = String(item.text || '').slice(0, 200) || '暂无正文摘录';

    const footer = document.createElement('div');
    footer.className = 'source-footer';
    if (item.sha1) {
      const archive = document.createElement('a');
      archive.className = 'archive-link';
      archive.href = '/archive?sha1=' + encodeURIComponent(item.sha1);
      archive.target = '_blank';
      archive.rel = 'noopener noreferrer';
      archive.textContent = '本地存档';
      footer.append(archive);
    }
    card.append(head, meta, excerpt, footer);
    return card;
  };
  if (!(citedNums instanceof Set)) {
    const fragment = document.createDocumentFragment();
    rows.forEach(item => fragment.append(makeCard(item)));
    container.append(fragment);
    return;
  }
  const byNumber = (a, b) => Number(a.n) - Number(b.n);
  const cited = rows.filter(item => citedNums.has(Number(item.n))).sort(byNumber);
  const others = rows.filter(item => !citedNums.has(Number(item.n))).sort(byNumber);
  const fragment = document.createDocumentFragment();
  cited.forEach(item => fragment.append(makeCard(item)));
  if (others.length) {
    const group = document.createElement('section');
    group.className = 'source-group';
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'source-toggle';
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute('aria-controls', 'source-more-body');
    const label = document.createElement('span');
    label.textContent = '另有 ' + others.length + ' 条检索结果';
    const arrow = document.createElement('span');
    arrow.className = 'source-toggle-arrow';
    arrow.setAttribute('aria-hidden', 'true');
    arrow.textContent = '▸';
    toggle.append(label, arrow);
    const body = document.createElement('div');
    body.className = 'source-group-body';
    body.id = 'source-more-body';
    body.hidden = true;
    others.forEach(item => body.append(makeCard(item)));
    toggle.addEventListener('click', () => {
      const willOpen = body.hidden;
      body.hidden = !willOpen;
      toggle.setAttribute('aria-expanded', String(willOpen));
      arrow.textContent = willOpen ? '▾' : '▸';
    });
    group.append(toggle, body);
    fragment.append(group);
  }
  container.append(fragment);
}

function renderAnswerText(text) {
  answerText.replaceChildren();
  const regex = /\[(\d+)\]/g;
  let lastIndex = 0;
  let match;
  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      answerText.append(document.createTextNode(text.slice(lastIndex, match.index)));
    }
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'cite-chip';
    chip.dataset.cite = match[1];
    chip.textContent = '[' + match[1] + ']';
    chip.setAttribute('aria-label', '跳到来源 ' + match[1]);
    answerText.append(chip);
    lastIndex = regex.lastIndex;
  }
  if (lastIndex < text.length) answerText.append(document.createTextNode(text.slice(lastIndex)));
  answerText.querySelectorAll('.cite-chip').forEach(chip => {
    chip.addEventListener('click', () => focusSource(chip.dataset.cite));
  });
}

function focusSource(number) {
  const target = document.getElementById('source-' + number);
  if (!target) return;
  target.scrollIntoView({block: 'center'});
  target.classList.remove('flash');
  void target.offsetWidth;
  target.classList.add('flash');
  window.setTimeout(() => target.classList.remove('flash'), 1900);
}

function reasonText(reason) {
  const known = {
    generator_insufficient: '现有证据不足以生成可靠答案。',
    no_citation: '生成结果没有提供引用，因此不展示答案。',
    invalid_citation: '生成结果引用了不存在的证据，因此不展示答案。',
    unsupported_claim: '生成结果中存在未被引用证据支持的陈述，因此不展示答案。',
    no_evidence: '没有检索到可用证据。',
    model_unavailable: '生成服务当前不可用。',
    timeout: '生成服务响应超时。',
    parse_error: '生成结果无法解析。',
    verification_unavailable: '引用校验服务暂时不可用。'
  };
  if (known[reason]) return known[reason];
  if (String(reason || '').startsWith('http_')) return '上游服务返回错误（HTTP ' + String(reason).slice(5) + '）。';
  return '本次回答未能通过可靠性检查。';
}

function resetAnswer() {
  answerPanel.hidden = true;
  answerText.replaceChildren();
  answerSources.replaceChildren();
  refusedSearch.hidden = true;
  answerMeta.textContent = '';
}

function showAnswered(data) {
  resetAnswer();
  answerPanel.hidden = false;
  resultsPanel.hidden = true;
  answerHeading.textContent = '答案';
  answerLabel.textContent = '可核验回答 · 点击编号核对来源';
  answerMeta.textContent = Math.round(Number(data.took_ms || 0)) + ' ms';
  const answer = String(data.answer || '');
  renderAnswerText(answer);
  const citedNums = new Set(Array.from(answer.matchAll(/\[(\d+)\]/g), match => Number(match[1])));
  renderSources(data.citations, answerSources, {withIds: true, citedNums});
  const support = data.verification && data.verification.citation_support_rate;
  setStatus('已回答 · ' + data.evidence_count + ' 条证据' + (support == null ? '' : ' · 引用支持率 ' + Math.round(support * 100) + '%'), 'ok');
}

function showRefused(data) {
  resetAnswer();
  answerPanel.hidden = false;
  resultsPanel.hidden = true;
  answerHeading.textContent = '未回答';
  answerLabel.textContent = '可靠性检查未通过';
  answerMeta.textContent = Math.round(Number(data.took_ms || 0)) + ' ms';
  const reason = document.createElement('p');
  reason.className = 'refuse-reason';
  reason.textContent = reasonText(data.reason);
  const code = document.createElement('div');
  code.className = 'reason-code';
  code.textContent = 'reason: ' + (data.reason || 'unknown');
  answerText.append(reason, code);
  renderSources(data.citations, answerSources, {withIds: true});
  refusedSearch.hidden = false;
  setStatus('未生成答案 · 为避免无依据回答，已保留证据供人工核对', 'warn');
}

async function showDegraded(data, query) {
  resetAnswer();
  answerPanel.hidden = false;
  answerHeading.textContent = '生成服务不可用';
  answerLabel.textContent = '已切换到检索结果';
  answerMeta.textContent = '';
  const reason = document.createElement('p');
  reason.className = 'refuse-reason';
  reason.textContent = reasonText(data.reason) + ' 已自动展示搜索证据，可先核对原文。';
  const code = document.createElement('div');
  code.className = 'reason-code';
  code.textContent = 'reason: ' + (data.reason || 'degraded');
  answerText.append(reason, code);
  setStatus('生成服务不可用 · 正在展示搜索证据', 'warn');
  try {
    const payload = await requestJson('/search?q=' + encodeURIComponent(query) + '&top=10', 30000);
    renderResults(payload, '搜索证据（降级）');
  } catch (error) {
    renderSources(data.citations, answerSources, {withIds: true});
    setStatus('生成服务不可用，搜索补充也失败：' + error.message, 'error');
  }
}

async function requestJson(path, timeoutMs) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    let response;
    try {
      response = await fetch(path, {signal: controller.signal, headers: {Accept: 'application/json'}});
    } catch (error) {
      if (error.name === 'AbortError') throw new RequestTimeout('请求超时');
      throw error;
    }
    const raw = await response.text();
    let data = null;
    try { data = JSON.parse(raw); } catch (_) {}
    if (!response.ok) {
      const message = data && data.error && data.error.message ? data.error.message : ('HTTP ' + response.status);
      const error = new Error(message);
      error.httpStatus = response.status;
      throw error;
    }
    if (!data) throw new Error('响应不是合法 JSON');
    return data;
  } finally {
    window.clearTimeout(timer);
  }
}

async function runSearch(query, label = '搜索结果') {
  setBusy(true);
  setStatus('正在检索本地索引…', 'loading');
  try {
    const payload = await requestJson('/search?q=' + encodeURIComponent(query) + '&top=10', 30000);
    renderResults(payload, label);
    setStatus('找到 ' + payload.results.length + ' 条结果 · ' + Math.round(Number(payload.took_ms || 0)) + ' ms', 'ok');
  } catch (error) {
    setStatus('搜索失败：' + error.message, 'error');
  } finally {
    setBusy(false);
  }
}

async function runAsk(query) {
  setBusy(true);
  resetAnswer();
  resultsPanel.hidden = true;
  setStatus('正在检索证据并生成答案，最长约 100 秒…', 'loading');
  try {
    const data = await requestJson('/ask?q=' + encodeURIComponent(query), 100000);
    if (data.status === 'answered') {
      showAnswered(data);
    } else if (data.status === 'refused') {
      showRefused(data);
    } else if (data.status === 'degraded') {
      await showDegraded(data, query);
    } else {
      throw new Error('未知状态：' + String(data.status));
    }
  } catch (error) {
    if (error.httpStatus === 400) {
      resetAnswer();
      answerPanel.hidden = false;
      answerHeading.textContent = '无法处理查询';
      answerLabel.textContent = '请修改问法';
      answerMeta.textContent = '';
      const reason = document.createElement('p');
      reason.className = 'refuse-reason';
      reason.textContent = '查询无有效词项，请换一种问法';
      answerText.append(reason);
      setStatus('查询无有效词项，请换一种问法', 'warn');
    } else if (error instanceof RequestTimeout) {
      await showDegraded({status: 'degraded', reason: 'timeout', citations: []}, query);
    } else {
      await showDegraded({status: 'degraded', reason: 'model_unavailable', citations: []}, query);
    }
  } finally {
    setBusy(false);
  }
}

function runCurrentQuery() {
  const query = input.value.trim();
  if (!query) {
    setStatus('请输入问题或关键词。', 'warn');
    input.focus();
    return;
  }
  history.replaceState(null, '', '?mode=' + mode + '&q=' + encodeURIComponent(query));
  if (mode === 'ask') runAsk(query);
  else runSearch(query);
}

form.addEventListener('submit', event => {
  event.preventDefault();
  if (!busy) runCurrentQuery();
});

input.addEventListener('input', updateShortAskHint);

modeButtons.forEach(button => {
  button.addEventListener('click', () => {
    if (busy) return;
    setMode(button.dataset.mode);
    setStatus(mode === 'ask' ? '已切换到问答模式，请输入可回答的问题。' : '已切换到搜索模式。', '', false);
    input.focus();
  });
});

refusedSearch.addEventListener('click', () => {
  const query = input.value.trim() || '中国人民大学';
  setMode('search');
  history.replaceState(null, '', '?mode=search&q=' + encodeURIComponent(query));
  runSearch(query);
});

const params = new URLSearchParams(location.search);
setMode(params.get('mode') === 'ask' ? 'ask' : 'search');
const initialQuery = (params.get('q') || '').trim();
if (initialQuery) {
  input.value = initialQuery;
  updateShortAskHint();
  runCurrentQuery();
}
