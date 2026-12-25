#!/usr/bin/env node
'use strict';
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const root = '/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论';
const html = fs.readFileSync(path.join(root, 'rag/answer/i4_ui/static/index.html'), 'utf8');
const base = 'http://127.0.0.1:8767';

function extractFunction(source, name) {
  const start = source.indexOf('function ' + name);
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
function element(tag) {
  const node = {tagName: String(tag).toUpperCase(), className: '', textContent: '',
    dataset: {}, children: [], append(...items) { this.children.push(...items); }};
  return node;
}
function serialize(node) {
  if (!node) return '';
  const attrs = [];
  if (node.className) attrs.push(`class="${node.className}"`);
  for (const [key, value] of Object.entries(node.dataset || {})) attrs.push(`data-${key}="${value}"`);
  if (node.href) attrs.push(`href="${node.href}"`);
  if (node.target) attrs.push(`target="${node.target}"`);
  if (node.rel) attrs.push(`rel="${node.rel}"`);
  return `<${node.tagName.toLowerCase()}${attrs.length ? ' ' + attrs.join(' ') : ''}>` +
    (node.textContent || '') + node.children.map(serialize).join('') + `</${node.tagName.toLowerCase()}>`;
}
const code = [
  'const ATTACHMENT_CACHE = new Map();',
  ...['safeAttachmentUrl', 'attachmentExtension', 'truncateAttachmentTitle',
      'loadAttachments', 'appendAttachmentSection'].map(name => extractFunction(html, name))
].join('\n');
const fetchCounts = new Map();
const context = {
  location: {href: base + '/'}, URL, Promise, document: {createElement: element},
  encodeURIComponent,
  requestJson: async target => {
    const sha1 = new URL(target, base).searchParams.get('sha1');
    fetchCounts.set(sha1, (fetchCounts.get(sha1) || 0) + 1);
    const response = await fetch(base + target);
    if (!response.ok) throw new Error('HTTP ' + response.status);
    return response.json();
  }
};
vm.createContext(context);
vm.runInContext(code, context);
const known = [
  '04d806d25fec4bb9335304895bbd922d77f40be6',
  '060dc4adbf0111c294eece7c04e8ed3d41d53e8a',
  '067fe82a1b9d0054046c28c7473d0aef8419298e'
];
const empty = [
  '00e25eb5311946a367f66c860d65d40770c3d74f',
  '01ac9e54030043d3d56ab9ef8685b70383fa01d5',
  '01b43d41108bc89491523ea1cc4deb3211660fa6'
];
(async () => {
  const rows = [];
  for (const sha1 of known) {
    const hosts = sha1 === known[0] ? [element('article'), element('article')] : [element('article')];
    const rendered = await Promise.all(hosts.map(host => context.appendAttachmentSection(host, sha1)));
    const details = hosts[0].children.find(node => node.className === 'attachment-section');
    const list = details && details.children.find(node => node.className === 'attachment-list');
    const items = list ? list.children : [];
    const links = items.map(item => item.children[0]);
    if (!rendered.every(Boolean) || !details || !items.length) throw new Error(sha1 + ': attachment block missing');
    if (!links.every(link => /^https?:/.test(link.href) && link.target === '_blank' && link.rel === 'noopener noreferrer')) {
      throw new Error(sha1 + ': unsafe link');
    }
    rows.push({sha1, rendered: true, item_count: items.length,
      fetch_count: fetchCounts.get(sha1), hosts_rendered: rendered.length,
      dom: serialize(details), links_ok: true});
  }
  const missing = [];
  for (const sha1 of empty) {
    const host = element('article');
    const rendered = await context.appendAttachmentSection(host, sha1);
    const hasBlock = host.children.some(node => node.className === 'attachment-section');
    if (rendered || hasBlock) throw new Error(sha1 + ': empty attachment block rendered');
    missing.push({sha1, rendered: false, block_present: false, fetch_count: fetchCounts.get(sha1)});
  }
  const payload = {
    checked_at: new Date().toISOString(), base,
    known_with_attachments: rows, known_without_attachments: missing,
    cache_dedupe: {sha1: known[0], fetch_count: fetchCounts.get(known[0]), expected: 1},
    source_integration: {
      result_card_hook: html.includes('appendAttachmentSection(body, item.sha1)'),
      citation_card_hook: html.includes('appendAttachmentSection(card, item.sha1)')
    }
  };
  payload.pass = rows.length === 3 && missing.length === 3 &&
    payload.cache_dedupe.fetch_count === 1 && payload.source_integration.result_card_hook &&
    payload.source_integration.citation_card_hook;
  const out = path.join(root, 'rag/answer/i4_4_ui_check.json');
  fs.writeFileSync(out + '.tmp', JSON.stringify(payload, null, 2));
  fs.renameSync(out + '.tmp', out);
  console.log(JSON.stringify({pass: payload.pass, cache: payload.cache_dedupe,
    known: rows.map(row => ({sha1: row.sha1, count: row.item_count, fetch: row.fetch_count})),
    empty: missing.map(row => row.sha1)}, null, 2));
})().catch(error => { console.error(error.stack || error); process.exit(1); });
