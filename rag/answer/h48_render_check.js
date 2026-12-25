const fs = require('fs');
const path = process.argv[2] || 'rag/current/static/index.html';
const html = fs.readFileSync(path, 'utf8');

class El {
  constructor(tag) {
    this.tagName = tag; this.children = []; this.className = ''; this.id = '';
    this.hidden = false; this.attrs = {}; this.listeners = {}; this._text = '';
    this.isFragment = tag === '#fragment';
  }
  set textContent(v) { this._text = String(v); }
  get textContent() { return this._text; }
  append(...nodes) {
    for (const node of nodes) {
      if (node && node.isFragment) this.children.push(...node.children);
      else this.children.push(node);
    }
  }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(name, fn) { this.listeners[name] = fn; }
}
global.document = {
  createElement: tag => new El(tag),
  createDocumentFragment: () => new El('#fragment'),
};
global.linkTitle = () => new El('a');
global.urlLine = () => new El('p');
global.dateBadge = () => new El('span');
global.staleBadge = () => null;

const start = html.indexOf('function renderSources(');
const stop = html.indexOf('\nfunction renderAnswerText', start);
if (start < 0 || stop < 0) throw new Error('renderSources not found');
eval(html.slice(start, stop));

const citations = [1,2,3,4,5].map(n => ({n, title: 't'+n, url: 'u'+n, text: 'x'+n}));
function run(cited) {
  const container = new El('div');
  renderSources(citations, container, {withIds: true, citedNums: cited});
  return container.children;
}
function cardCount(nodes) {
  return nodes.filter(x => x.className === 'source-card').length;
}
function group(nodes) {
  return nodes.find(x => x.className === 'source-group');
}
const partial = run(new Set([1,2]));
const g1 = group(partial);
const body1 = g1.children.find(x => x.className === 'source-group-body');
const toggle1 = g1.children.find(x => x.className === 'source-toggle');
toggle1.listeners.click();
const opened = body1.hidden === false && toggle1.children[1].textContent === '▾';
toggle1.listeners.click();
const closed = body1.hidden === true && toggle1.children[1].textContent === '▸';
const all = run(new Set([1,2,3,4,5]));
const none = run(new Set());
const g3 = group(none);
const body3 = g3.children.find(x => x.className === 'source-group-body');
const flat = run(null);
const result = {
  partial_outside_cards: cardCount(partial),
  partial_group: !!g1,
  partial_label: toggle1.children[0].textContent,
  partial_inside_cards: cardCount(body1.children),
  toggle_open_arrow_ok: opened,
  toggle_close_arrow_ok: closed,
  all_cited_cards: cardCount(all),
  all_cited_has_group: !!group(all),
  none_cited_outside_cards: cardCount(none),
  none_cited_inside_cards: cardCount(body3.children),
  refused_flat_cards: cardCount(flat),
  refused_has_group: !!group(flat),
};
const ok = result.partial_outside_cards === 2 && result.partial_group &&
  result.partial_label === '另有 3 条检索结果' && result.partial_inside_cards === 3 &&
  result.toggle_open_arrow_ok && result.toggle_close_arrow_ok &&
  result.all_cited_cards === 5 && !result.all_cited_has_group &&
  result.none_cited_outside_cards === 0 && result.none_cited_inside_cards === 5 &&
  result.refused_flat_cards === 5 && !result.refused_has_group;
console.log(JSON.stringify({pass: ok, ...result}, null, 2));
process.exit(ok ? 0 : 1);
