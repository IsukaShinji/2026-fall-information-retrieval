#!/usr/bin/env python3
"""C0 build: block extraction, chunking pilot, page sample, para DB."""
import os, sys, re, csv, json, sqlite3, random, hashlib, argparse, unicodedata
from pathlib import Path
from collections import Counter, defaultdict
from html.parser import HTMLParser

HOME = Path.home(); WORK = HOME / 'search3_work'; HTML = WORK / 'html'
sys.path.insert(0, str(WORK / 'logs'))
import build_full_index_v2 as b2
import jieba
jieba.setLogLevel(60)

DB = WORK / 'full_index_v2/full_index_544615_simhash.sqlite'
OUT = WORK / 'rag/c0'
OUT.mkdir(parents=True, exist_ok=True)
VOID_TAGS = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
H_TAGS = {'h1','h2','h3','h4','h5','h6'}
SOFT_SKIP = {'script','style','noscript','nav','footer'}
BLOCKISH = H_TAGS | {'p','pre','blockquote','li','td','th','div','table','ul','ol','section','article','main','body'}
CHROME_TOK = re.compile(r'(?:^|[-_\s])(nav|navbar|navi|menu|subnav|breadcrumb|crumb|logo|footer|copyright|qrcode|top_nav|topnav|site-nav|header|top)(?:[-_\s]|$)')
NAV_WORDS = set('首页 学院概况 学院简介 现任领导 机构设置 新闻公告 学院新闻 师资队伍 人才培养 科学研究 合作交流 校友名录 English 联系我们 院长信箱 教师入口 学生 考试与成绩 选课与退课 境外学习 辅修 转专业 推免专区 教室借用 评估评教 科研与实践 毕业论文 招生信息 党建引领 学生天地 新闻动态 通知公告 教学培养 本科生培养 研究生培养 科研工作 党团工作 国际交流 终身学习 校友之家 社会服务 国内合作 智库建设 培训项目'.split())

class ANode:
    __slots__ = ('tag','attrs','children')
    def __init__(self, tag, attrs=None):
        self.tag = tag; self.attrs = attrs or {}; self.children = []

class ATreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = ANode('#document'); self.stack = [self.root]
    def handle_starttag(self, tag, attrs):
        node = ANode(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS: self.stack.append(node)
    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(ANode(tag, dict(attrs)))
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]; return
    def handle_data(self, data):
        if data: self.stack[-1].children.append(data)

def clean(t): return re.sub(r'\s+', ' ', t).strip()

def raw_text(node):
    parts = []; stack = [node]
    while stack:
        x = stack.pop()
        if isinstance(x, str): parts.append(x)
        else: stack.extend(reversed(x.children))
    return clean(' '.join(parts))

def has_real_content(node):
    stack = [node]
    while stack:
        x = stack.pop()
        if isinstance(x, str): continue
        t = x.tag
        if t in H_TAGS and len(raw_text(x)) >= 8: return True
        if t == 'p':
            s = raw_text(x)
            if len(s) >= 100 and re.search(r'[。！？；]', s): return True
        if t == 'table': return True
        stack.extend(x.children)
    return False

def is_chrome(node):
    if node.tag in SOFT_SKIP: return True
    tok = (node.attrs.get('class') or '') + ' ' + (node.attrs.get('id') or '')
    m = CHROME_TOK.search(tok.lower())
    if not m: return False
    return not has_real_content(node)

def text_of(node):
    parts = []; stack = [node]
    while stack:
        x = stack.pop()
        if isinstance(x, str): parts.append(x)
        elif x.tag in SOFT_SKIP or is_chrome(x): continue
        else: stack.extend(reversed(x.children))
    return clean(' '.join(parts))

def direct_desc(node, tag):
    out = []; stack = list(reversed(getattr(node, 'children', [])))
    while stack:
        x = stack.pop()
        if isinstance(x, str): continue
        t = x.tag
        if t == tag: out.append(x)
        elif t in ('table','ul','ol'): continue
        else: stack.extend(reversed(x.children))
    return out

class Blk:
    __slots__ = ('kind','text','hpath','start','end','level')
    def __init__(self, kind, text, hpath, level=0):
        self.kind = kind; self.text = text; self.hpath = list(hpath)
        self.start = 0; self.end = 0; self.level = level

def extract_blocks(root):
    blocks = []; hstack = []
    def walk(node):
        for ch in getattr(node, 'children', []):
            if isinstance(ch, str) or is_chrome(ch): continue
            tag = ch.tag
            if tag in H_TAGS:
                t = text_of(ch)
                if t:
                    lv = int(tag[1])
                    while hstack and hstack[-1][0] >= lv: hstack.pop()
                    hstack.append((lv, t))
                    blocks.append(Blk('heading', t, [x[1] for x in hstack], lv))
            elif tag == 'table':
                rows = []
                for tr in direct_desc(ch, 'tr'):
                    cells = [text_of(c) for c in tr.children if not isinstance(c, str) and c.tag in ('td','th')]
                    if cells: rows.append(' | '.join(cells))
                if rows: blocks.append(Blk('table', '\n'.join(rows), [x[1] for x in hstack]))
            elif tag in ('ul','ol'):
                for li in direct_desc(ch, 'li'):
                    t = text_of(li)
                    if t: blocks.append(Blk('list_item', t, [x[1] for x in hstack]))
            elif tag in ('p','pre','blockquote'):
                t = text_of(ch)
                if t: blocks.append(Blk('p', t, [x[1] for x in hstack]))
            elif tag == 'li':
                t = text_of(ch)
                if t: blocks.append(Blk('list_item', t, [x[1] for x in hstack]))
            elif tag == 'div':
                if any(not isinstance(c, str) and c.tag in BLOCKISH for c in ch.children): walk(ch)
                else:
                    t = text_of(ch)
                    if t: blocks.append(Blk('p', t, [x[1] for x in hstack]))
            else:
                walk(ch)
    walk(root)
    return trim_nav_prefix([b for b in blocks if not is_nav(b)])

def is_nav(b):
    t = b.text
    if t.startswith(('首页','当前位置','您当前所在的位置')) and len(t) <= 150: return True
    if 'English' in t and len(t) <= 300: return True
    if b.kind == 'heading' and len(t) <= 8 and t in NAV_WORDS: return True
    if b.kind == 'list_item' and len(t) <= 120:
        if t.strip() in NAV_WORDS: return True
        if sum(1 for w in NAV_WORDS if w in t) >= 2: return True
    if len(t) <= 400 and not re.search(r'[。！？；]', t):
        toks = [x for x in re.split(r'[\s+|·/\\]+', t) if x]
        if len(toks) >= 6 and sum(1 for x in toks if len(x) <= 10) / len(toks) >= 0.7 \
           and sum(1 for w in NAV_WORDS if w in t) >= 1:
            return True
    return False

def navish(b):
    if is_nav(b): return True
    if b.kind == 'heading' and len(b.text) < 10: return True
    return len(b.text) <= 400 and not re.search(r'[。！？；]', b.text)

def trim_nav_prefix(blocks):
    ai = None
    for i, b in enumerate(blocks):
        if b.kind == 'heading' and len(b.text) >= 10: ai = i; break
        if b.kind == 'p' and ((len(b.text) >= 40 and re.search(r'[。！？；]', b.text)) or len(b.text) >= 100):
            ai = i; break
    if ai is None: return blocks
    j = 0
    while j < ai and navish(blocks[j]): j += 1
    if j < ai: return blocks  # non-nav block before anchor: keep everything
    return blocks[ai:]

def build_doc_text(blocks):
    parts = []; pos = 0
    for b in blocks:
        if not b.text: continue
        if parts: pos += 1
        b.start = pos; parts.append(b.text); pos += len(b.text); b.end = pos
    return '\n'.join(parts)

def sentence_pieces(text, max_len):
    out = []; i = 0
    while i < len(text):
        remain = text[i:]
        if len(remain) <= max_len: out.append((i, len(text))); break
        window = remain[:max_len]
        ms = list(re.finditer(r'[。！？；!?;]', window))
        cut = ms[-1].end() if ms else max_len
        if cut <= 0: cut = max_len
        out.append((i, i+cut)); i += cut
    return out

def chunk_blocks(blocks, doc_text, target=400, hard=600, min_len=200):
    paras = []; splits = []
    blocks = [b for b in blocks if b.text and b.text.strip()]
    table_blocks = []; table_ok = set()
    for b in blocks:
        if b.kind == 'table':
            table_blocks.append(b); pos = b.start
            for r in b.text.split('\n'):
                table_ok.add(pos); pos += len(r); table_ok.add(pos); pos += 1
    def in_table_row(pt):
        for b in table_blocks:
            if b.start < pt < b.end: return True
        return False
    def is_end(pt): return doc_text[pt-1] in '。！？；\n'
    table_starts = {b.start for b in table_blocks}
    def ok(pt): return pt > 0 and pt not in table_starts and not in_table_row(pt)
    def emit(st, en, hp):
        while st < en and doc_text[st].isspace(): st += 1
        while en > st and doc_text[en-1].isspace(): en -= 1
        if en > st: paras.append((st, en, doc_text[st:en], hp))
    cur_start = None; cur_end = None; cur_hp = ''
    def flush_upto(force=False):
        nonlocal cur_start, cur_end, cur_hp
        if cur_start is None: return
        while cur_start < cur_end and doc_text[cur_start].isspace(): cur_start += 1
        while cur_start is not None and cur_start < cur_end:
            ln = cur_end - cur_start
            if ln < min_len and not force: return
            hi = min(cur_start + target, cur_end)
            cands = [pt for pt in range(cur_start + min_len, hi + 1) if is_end(pt) and ok(pt)]
            if cands:
                cut = max(cands)
            elif ln >= hard:
                hi2 = min(cur_start + hard, cur_end)
                cands = [pt for pt in range(cur_start + min_len, hi2 + 1) if is_end(pt) and ok(pt)]
                cut = max(cands) if cands else hi2
                while ok(cut) is False and cut < cur_end: cut += 1
            else:
                if force:
                    cut = cur_end
                else:
                    return
            emit(cur_start, cut, cur_hp)
            cur_start = cut
            while cur_start < cur_end and doc_text[cur_start].isspace(): cur_start += 1
        cur_start = None; cur_end = None
    def emit_table(b):
        hp = ' > '.join(b.hpath); rows = b.text.split('\n'); header = rows[0] if rows else ''
        offs = []; pos = 0
        for r in rows: offs.append((pos, pos + len(r))); pos += len(r) + 1
        idx = 0; parts = 0; first = True
        while idx < len(rows):
            st_i = idx; cur_len = 0; end_i = idx - 1
            while idx < len(rows):
                add = len(rows[idx]) + (1 if end_i >= st_i else 0)
                if end_i >= st_i and cur_len + add > 800: break
                cur_len += add; end_i = idx; idx += 1
            if end_i < st_i: end_i = st_i
            tag_hp = hp if first else hp + f' > 表头: {header[:100]}'
            if cur_len <= 2000:
                emit(b.start + offs[st_i][0], b.start + offs[end_i][1], tag_hp); parts += 1
            else:
                base = b.start + offs[st_i][0]
                for s2, e2 in sentence_pieces(rows[st_i], 2000):
                    emit(base + s2, base + e2, tag_hp); parts += 1
                idx = st_i + 1
            first = False
        splits.append({'kind':'table','reason':'oversize_table_rows_with_header','parts':parts,'header':header[:80]})
    for i, b in enumerate(blocks):
        if b.kind == 'table':
            if b.end - b.start > hard:
                flush_upto(force=True)
                emit_table(b); cur_start = cur_end = None; cur_hp = ''
            else:
                if cur_start is None: cur_start = b.start; cur_hp = ' > '.join(b.hpath)
                cur_end = b.end; flush_upto()
            continue
        if cur_start is None:
            cur_start = b.start; cur_hp = ' > '.join(b.hpath)
        cur_end = b.end
        nxt = blocks[i+1] if i+1 < len(blocks) else None
        if nxt and nxt.kind == 'table' and nxt.end - nxt.start <= hard:
            continue
        flush_upto()
    flush_upto(force=True)
    capped = []
    for st, en, t, hp in paras:
        if en - st > 2000:
            for s2, e2 in sentence_pieces(doc_text[st:en], 2000):
                capped.append((st+s2, st+e2, doc_text[st+s2:st+e2], hp))
            splits.append({'kind':'para','reason':'post_cap_split'})
        else:
            capped.append((st, en, t, hp))
    return capped, splits

def parse_page(sha1, url, title):
    fp = HTML / sha1[:2] / (sha1 + '.html')
    if not fp.exists(): return None
    try:
        html = b2.decode_html(fp.read_bytes())
        p = ATreeBuilder(); p.feed(html); p.close()
        blocks = extract_blocks(p.root); text = build_doc_text(blocks)
        paras, splits = chunk_blocks(blocks, text)
    except Exception as e:
        return {'sha1': sha1, 'url': url, 'title': title, 'error': repr(e)}
    return {'sha1': sha1, 'url': url, 'title': title, 'text': text, 'paras': paras, 'splits': splits,
            'tables': sum(1 for b in blocks if b.kind == 'table'),
            'lists': sum(1 for b in blocks if b.kind == 'list_item'),
            'blocks': len(blocks), 'blist': blocks, 'text_len': len(text),
            'max_len': max((e-s for s, e, _, _ in paras), default=0)}

def load_gold():
    rows = [json.loads(l) for l in open(WORK/'rag/eval/queries_dev.jsonl', encoding='utf-8')]
    cand = {}
    with open(WORK/'rag/eval/candidates_20261120.csv', newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f): cand[r['candidate_id']] = r
    out = []; seen = set()
    for r in rows:
        if not r['answerable']: continue
        c = cand[r['source_candidate_id']]
        if c['sha1'] in seen: continue
        seen.add(c['sha1'])
        out.append({'sha1': c['sha1'], 'url': c['gold_url'], 'title': c['title'], 'reason': 'gold_dev_answerable'})
    return out

def reservoir(conn, n, seed=20261120, exclude=None):
    exclude = exclude or set(); rng = random.Random(seed); res = []; seen = 0
    cur = conn.execute('select sha1,url,title from doc where body_len>=50')
    while True:
        batch = cur.fetchmany(5000)
        if not batch: break
        for sha1, url, title in batch:
            if sha1 in exclude: continue
            seen += 1
            if len(res) < n: res.append({'sha1': sha1, 'url': url, 'title': title})
            else:
                j = rng.randrange(seen)
                if j < n: res[j] = {'sha1': sha1, 'url': url, 'title': title}
    return res

def build_db(pages, path):
    if path.exists(): path.unlink()
    conn = sqlite3.connect(path)
    conn.executescript('''
      PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
      CREATE TABLE doc_text(sha1 TEXT PRIMARY KEY,url TEXT,title TEXT,text TEXT,text_sha256 TEXT);
      CREATE TABLE para(para_id INTEGER PRIMARY KEY,sha1 TEXT,url TEXT,title TEXT,text TEXT,
                        char_start INTEGER,char_end INTEGER,heading_path TEXT,pagerank REAL);
      CREATE VIRTUAL TABLE para_fts USING fts5(content, content='', tokenize='unicode61');
      CREATE INDEX idx_para_sha1 ON para(sha1);
    ''')
    pr = {}; mismatch = 0; dup = 0; pid = 0
    for p in pages:
        conn.execute('INSERT INTO doc_text VALUES(?,?,?,?,?)',
                     (p['sha1'], p['url'], p['title'], p['text'], hashlib.sha256(p['text'].encode()).hexdigest()))
        for st, en, t, hp in p['paras']:
            pid += 1
            if p['text'][st:en] != t: mismatch += 1
            conn.execute('INSERT INTO para VALUES(?,?,?,?,?,?,?,?,?)',
                         (pid, p['sha1'], p['url'], p['title'], t, st, en, hp, p.get('pagerank')))
            conn.execute('INSERT INTO para_fts(rowid,content) VALUES(?,?)',
                         (pid, ' '.join(x for x in jieba.cut(t) if x.strip())))
    conn.commit()
    stats = {'docs': conn.execute('select count(*) from doc_text').fetchone()[0],
             'paras': conn.execute('select count(*) from para').fetchone()[0],
             'fts': conn.execute('select count(*) from para_fts').fetchone()[0],
             'offset_mismatch': mismatch,
             'max_len': conn.execute('select max(char_end-char_start) from para').fetchone()[0],
             'empty': conn.execute("select count(*) from para where trim(text)=''").fetchone()[0]}
    conn.commit(); conn.close()
    return stats

def boundary_audit(p):
    blocks = p.get('blist') or []; paras = p['paras']
    table_breaks = []; list_breaks = []
    row_offsets = {}
    for b in blocks:
        if b.kind == 'table':
            rows = b.text.split('\n'); offs = []; pos = 0
            for r in rows: offs.append((pos, pos+len(r))); pos += len(r)+1
            row_offsets[id(b)] = ({b.start+o[0] for o in offs}, {b.start+o[1] for o in offs})
    for st, en, t, hp in paras:
        for pt in (st, en):
            for b in blocks:
                if b.kind == 'table' and b.start < pt < b.end:
                    ss, ee = row_offsets[id(b)]
                    if pt not in ss and pt not in ee and p['text'][b.start:pt].strip():
                        table_breaks.append({'at': pt, 'block_start': b.start, 'kind': 'table'})
                elif b.kind in ('list_item', 'li') and b.start < pt < b.end and p['text'][pt-1] not in '。！？；\n \t':
                    list_breaks.append({'at': pt, 'block_start': b.start, 'kind': 'list_item'})
    return {'tables': sum(1 for b in blocks if b.kind=='table'),
            'table_rows': sum(len(b.text.split('\n')) for b in blocks if b.kind=='table'),
            'lists': sum(1 for b in blocks if b.kind=='list_item'),
            'table_breaks': len(table_breaks), 'list_breaks': len(list_breaks),
            'break_examples': (table_breaks+list_breaks)[:3],
            'max_len': p['max_len'], 'paras': len(paras)}

def write_boundary_md(pages, path, json_path):
    bpages = [p for p in pages if p['reason'] == 'boundary_table_list']
    lines = ['# C0 边界样本逐条判定', '',
             f'- 样本数：{len(bpages)}',
             '- 判定口径：段落边界若落在表格行内部（非行首/行尾）记为表格断裂；落在列表项内部记为列表断裂。',
             '- offset 相对 doc_text；表格按行拆并把表头写入 heading_path；列表项不拆散引导句。', '']
    audits = []
    for i, p in enumerate(bpages, 1):
        au = boundary_audit(p); au['sha1'] = p['sha1']; au['url'] = p['url']; audits.append(au)
        ok = au['table_breaks'] == 0 and au['list_breaks'] == 0 and au['max_len'] <= 2000
        verdict = 'PASS：未见表格/列表断裂' if ok else 'FAIL：存在断裂，需修'
        lines += [f'## {i}. {p["sha1"][:10]}  tables={au["tables"]} rows={au["table_rows"]} lists={au["lists"]} paras={au["paras"]} max_len={au["max_len"]}',
                  f'- URL: {p["url"]}',
                  f'- 判定：{verdict}（表格断裂 {au["table_breaks"]}，列表断裂 {au["list_breaks"]}）',
                  f'- splits: {json.dumps(p["splits"], ensure_ascii=False) if p["splits"] else "[]"}', '']
    path.write_text('\n'.join(lines), encoding='utf-8')
    summary = {'samples': len(audits), 'pass': sum(1 for a in audits if a['table_breaks']==0 and a['list_breaks']==0 and a['max_len']<=2000),
               'table_breaks': sum(a['table_breaks'] for a in audits), 'list_breaks': sum(a['list_breaks'] for a in audits),
               'max_len': max((a['max_len'] for a in audits), default=0), 'items': audits}
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    return summary

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--total', type=int, default=400)
    ap.add_argument('--seed', type=int, default=20261120)
    a = ap.parse_args()
    conn = sqlite3.connect('file:' + str(DB) + '?mode=ro', uri=True)
    gold = load_gold(); gold_ids = {g['sha1'] for g in gold}
    pool = reservoir(conn, 900, seed=a.seed, exclude=gold_ids)
    pages = []; seen = set()
    for g in gold:
        p = parse_page(g['sha1'], g['url'], g['title'])
        if not p or 'error' in p: print('GOLD_PARSE_FAIL', g['sha1'], p and p.get('error')); continue
        p['reason'] = 'gold_dev_answerable'; p['pagerank'] = None; pages.append(p); seen.add(g['sha1'])
    tbl = []; lst = []; rand = []
    for r in pool:
        if r['sha1'] in seen: continue
        p = parse_page(r['sha1'], r['url'], r['title'])
        if not p or 'error' in p: continue
        if len(tbl) < 10 and p['tables'] > 0: p['reason'] = 'boundary_table_list'; tbl.append(p)
        elif len(lst) < 10 and p['lists'] > 0: p['reason'] = 'boundary_table_list'; lst.append(p)
        else: p['reason'] = 'random_control'; rand.append(p)
        seen.add(r['sha1'])
        if len(tbl) >= 10 and len(lst) >= 10 and len(rand) >= a.total - len(gold) - 20: break
    pages += tbl + lst
    need = a.total - len(pages)
    pages += rand[:max(0, need)]
    for p in pages:
        row = conn.execute('select pagerank from doc where sha1=?', (p['sha1'],)).fetchone()
        p['pagerank'] = float(row[0] or 0) if row else 0.0
    conn.close()
    summary = {'total': len(pages), 'gold': sum(p['reason']=='gold_dev_answerable' for p in pages),
               'boundary': sum(p['reason']=='boundary_table_list' for p in pages),
               'random': sum(p['reason']=='random_control' for p in pages),
               'empty_paras': sum(1 for p in pages for st,en,t,h in p['paras'] if not t.strip()),
               'max_len': max((p['max_len'] for p in pages), default=0),
               'paras': sum(len(p['paras']) for p in pages)}
    (OUT/'c0_pages.json').write_text(json.dumps([{k:v for k,v in p.items() if k not in ('text','blist')} for p in pages],
                                                ensure_ascii=False, indent=1), encoding='utf-8')
    dbstats = build_db(pages, OUT/'c0_para.sqlite')
    bsum = write_boundary_md(pages, OUT/'c0_boundary_samples.md', OUT/'c0_boundary_review.json')
    summary['boundary_review'] = {k:v for k,v in bsum.items() if k!='items'}
    lens = sorted(en-st for p in pages for st, en, t, h in p['paras'])
    pick = lambda q: lens[min(len(lens)-1, int(q*len(lens)))] if lens else 0
    summary['para_len'] = {'n': len(lens), 'p50': pick(0.50), 'p90': pick(0.90), 'p95': pick(0.95),
                           'max': lens[-1] if lens else 0, 'over400': sum(1 for x in lens if x > 400),
                           'over600': sum(1 for x in lens if x > 600)}
    summary['db'] = dbstats
    (OUT/'c0_build_stats.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))
    for p in pages[:3]:
        print(p['sha1'][:10], p['reason'], 'text', p['text_len'], 'paras', len(p['paras']), 'max', p['max_len'])
        for st,en,t,h in p['paras'][:2]: print('  ', st, en, len(t), t[:60].replace('\n',' '))

if __name__ == '__main__':
    main()
