const fs = require('fs');
const html = fs.readFileSync(process.argv[2] || 'rag/current/static/index.html', 'utf8');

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
global.document = {createElement: tag => new El(tag), createDocumentFragment: () => new El('#fragment')};
global.linkTitle = () => new El('a');
global.urlLine = () => new El('p');
global.dateBadge = () => new El('span');
global.staleBadge = () => null;

function extract(startMarker, stopMarker) {
  const start = html.indexOf(startMarker);
  const stop = html.indexOf(stopMarker, start);
  if (start < 0 || stop < 0) throw new Error('missing ' + startMarker);
  return html.slice(start, stop);
}
eval(extract('function docIdentity(', '\nfunction renderResults('));
eval(extract('function renderSources(', '\nfunction renderAnswerText'));

const rows = [
  {n:1, sha1:'A', title:'A1', url:'ua', text:'a1'},
  {n:2, sha1:'A', title:'A2', url:'ua', text:'a2'},
  {n:3, sha1:'B', title:'B1', url:'ub', text:'b1'},
  {n:4, sha1:'B', title:'B2', url:'ub', text:'b2'},
  {n:5, sha1:'C', title:'C1', url:'uc', text:'c1'},
];
function tags(card) {
  const meta = card.children.find(x => x.className === 'meta');
  return meta ? meta.children.filter(x => x.className === 'same-doc').length : 0;
}
function cardById(nodes, n) {
  for (const node of nodes) {
    if (node.id === 'source-' + n) return node;
    const found = cardById(node.children || [], n);
    if (found) return found;
  }
  return null;
}
function run(cited) {
  const container = new El('div');
  renderSources(rows, container, {withIds:true, citedNums:cited});
  return container.children;
}
const flat = run(new Set([1,2,3,4,5]));
const grouped = run(new Set([1]));
const dupRank = duplicateDocIds([
  {rank:1, sha1:'A'}, {rank:2, sha1:'A'}, {rank:3, sha1:'B'}, {rank:4, sha1:'B'},
], item => item.rank);
const result = {
  flat_marks: [1,2,3,4,5].map(n => tags(cardById(flat,n))),
  grouped_marks: [1,2,3,4,5].map(n => tags(cardById(grouped,n))),
  search_duplicate_ranks: [...dupRank].sort((a,b)=>a-b),
};
// noDup uses same A/B duplicates; build a genuinely unique set
const unique = rows.map((x,i) => ({...x, sha1:'U'+i}));
const container = new El('div');
renderSources(unique, container, {withIds:true, citedNums:new Set([1,2,3,4,5])});
result.unique_marks = [1,2,3,4,5].map(n => tags(cardById(container.children,n)));
const ok = JSON.stringify(result.flat_marks) === JSON.stringify([0,1,0,1,0]) &&
  JSON.stringify(result.grouped_marks) === JSON.stringify([0,1,0,1,0]) &&
  JSON.stringify(result.search_duplicate_ranks) === JSON.stringify([2,4]) &&
  JSON.stringify(result.unique_marks) === JSON.stringify([0,0,0,0,0]);
console.log(JSON.stringify({pass: ok, ...result}, null, 2));
process.exit(ok ? 0 : 1);
