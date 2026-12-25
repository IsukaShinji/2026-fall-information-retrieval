#!/usr/bin/env node
'use strict';
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const root = '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论';
const htmlPath = path.join(root, 'rag/answer/i4_ui/static/index.html');
const dataPath = path.join(root, 'rag/answer/i4_2_highlight.json');
const html = fs.readFileSync(htmlPath, 'utf8');
const matcherCode = html.split('/* I4.2_MATCHER_BEGIN */')[1].split('/* I4.2_MATCHER_END */')[0];

function extractFunction(source, name) {
  const start = source.indexOf('function ' + name);
  if (start < 0) throw new Error('missing function ' + name);
  let depth = 0, opened = false;
  for (let index = start; index < source.length; index += 1) {
    if (source[index] === '{') { depth += 1; opened = true; }
    else if (source[index] === '}') {
      depth -= 1;
      if (opened && depth === 0) return source.slice(start, index + 1);
    }
  }
  throw new Error('unterminated function ' + name);
}
const renderCode = extractFunction(html, 'renderHighlightedExcerpt');
const data = JSON.parse(fs.readFileSync(dataPath, 'utf8'));
const results = [];
for (const item of data.cases) {
  const context = {window: {}, document: {
    createTextNode: text => ({nodeType: 3, textContent: String(text)}),
    createElement: tag => ({tagName: String(tag).toUpperCase(), dataset: {}, children: [],
      append(...nodes) { this.children.push(...nodes); }})
  }};
  vm.createContext(context);
  vm.runInContext(matcherCode, context);
  vm.runInContext(renderCode, context);
  const claims = context.window.I4Highlight.splitSentences(item.answer);
  let picked = null;
  item.citations.forEach(citation => {
    const match = context.window.I4Highlight.bestMatch(item.answer, citation.text || '');
    if (match && (!picked || match.score > picked.match.score)) {
      picked = {citation, match};
    }
  });
  if (!picked) throw new Error(item.qid + ': no sentence match >= 0.35');
  const container = context.document.createElement('p');
  context.document = context.document;
  vm.runInContext('renderHighlightedExcerpt(__container, __text, __claim)', Object.assign(context, {
    __container: container, __text: picked.citation.text || '', __claim: item.answer
  }));
  const mark = container.children.find(node => node.tagName === 'MARK');
  if (!mark || mark.className !== 'claim-highlight') {
    throw new Error(item.qid + ': highlight mark missing');
  }
  const numbers = (String(item.answer || '').replace(/\[\d+\]/g, '').match(/\d+(?:\.\d+)?/g) || []);
  const nounHit = (item.expected_nouns || []).filter(noun => mark.textContent.includes(noun));
  const numberHit = numbers.filter(number => mark.textContent.includes(number));
  if (!nounHit.length && !numberHit.length) {
    throw new Error(item.qid + ': highlighted sentence lacks claim number/proper noun');
  }
  results.push({qid: item.qid, score: picked.match.score,
    highlight_sentence: mark.textContent, number_hits: numberHit,
    proper_noun_hits: nounHit, highlight_span_exists: true,
    claim_sentences: claims.map(claim => claim.text),
    citation_url: picked.citation.url});
}
data.highlight_check = {assertions: results, pass: true,
  checked_at: new Date().toISOString(), matcher_threshold: 0.35};
const tmp = dataPath + '.tmp';
fs.writeFileSync(tmp, JSON.stringify(data, null, 2));
fs.renameSync(tmp, dataPath);
console.log(JSON.stringify(results, null, 2));
