#!/usr/bin/env python3
"""H47-B3 read-only score chain for dev-001 e2501a34 after /ask limit 60."""

import hashlib
import importlib.util
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论')
SERVER = PROJECT / 'rag/current/server.py'
DEV = Path.home() / 'search3_work/rag/eval/queries_dev.jsonl'
DOC_DB = Path.home() / 'search3_work/full_index_v2/full_index_544615_simhash.sqlite'
PARA_DB = Path.home() / 'search3_work/para_index_v1/para.sqlite'
OUT = PROJECT / 'rag/answer/h47b3_chain.json'
TARGET = 'e2501a34072a017b4e7889afa1e9b30d5843d229'
TARGET_PARA = 2752882


def load_server():
    spec = importlib.util.spec_from_file_location('srv_h47b3', SERVER)
    module = importlib.util.module_from_spec(spec)
    sys.modules['srv_h47b3'] = module
    spec.loader.exec_module(module)
    return module


def atomic_json(path, payload):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    os.replace(tmp, path)


def para_row(scored, para_id):
    for rank, (score, para) in enumerate(scored, 1):
        if int(para['para_id']) == int(para_id):
            return {'rank_in_stage': rank, 'score': float(score),
                    'sha1': para['sha1'], 'doc_rank': para.get('doc_rank'),
                    'char_start': para.get('char_start'),
                    'heading_path': para.get('heading_path') or '',
                    'text_head': (para.get('text') or '')[:160]}
    return None


def main():
    srv = load_server()
    rows = [json.loads(line) for line in DEV.read_text(encoding='utf-8').splitlines()
            if line.strip()]
    rows = [row for row in rows if row.get('answerable')]
    qrow = next(row for row in rows if row['qid'] == 'dev-001')
    q = qrow['query']
    dconn = sqlite3.connect('file:' + str(DOC_DB) + '?mode=ro', uri=True)
    pconn = sqlite3.connect('file:' + str(PARA_DB) + '?mode=ro&immutable=1', uri=True)
    pconn.execute('PRAGMA query_only=ON')
    try:
        intent = srv.parse_time_intent(q)
        _original, used, expr, semantics, nhits = srv.fast_query(dconn, q)
        docs = srv.Q.search(dconn, expr, srv.DOC_TOP_K, 3.0, 1.0)
        factors, tree_diag = srv.entity_tree_doc_info(
            q, [(row[0], row[2]) for row in docs], pconn,
            max_chars=srv.ENTITY_TREE_ASK_MAX_QUERY_CHARS)
        # Document chain: BM25 lower is better; utility=-BM25 higher is better.
        doc_chain = []
        for index, row in enumerate(docs, 1):
            factor = factors.get(row[0], 1.0)
            bm25 = float(row[6])
            doc_chain.append({
                'bm25_rank': index, 'sha1': row[0], 'title': row[2] or '',
                'doc_bm25': bm25, 'factor': factor,
                'bm25_after_factor': bm25 * factor,
                'doc_utility': -bm25, 'doc_adjusted_utility': -bm25 * factor,
            })
        adjusted_order = sorted(doc_chain, key=lambda z: z['bm25_after_factor'])
        for rank, item in enumerate(adjusted_order, 1):
            item['rank_after_factor'] = rank
        target_doc = next(item for item in doc_chain if item['sha1'] == TARGET)
        sixth_doc = adjusted_order[5] if len(adjusted_order) >= 6 else None
        # Paragraph chain exactly mirrors retrieve_for_ask stages.
        pool = []
        body_texts = {}
        for rank, row in enumerate(docs, 1):
            sha1, url, title, pagerank, body_len, simhash, bm25 = row
            paras = pconn.execute(
                'SELECT para_id,text,char_start,char_end,heading_path FROM para '
                'WHERE sha1=? ORDER BY para_id', (sha1,)).fetchall()
            for para_id, text, start, end, heading_path in paras:
                item = {'para_id': para_id, 'sha1': sha1, 'url': url,
                        'title': title, 'text': text, 'char_start': start,
                        'char_end': end, 'heading_path': heading_path,
                        'doc_rank': rank, 'doc_bm25': float(bm25)}
                pool.append(item)
                body_texts.setdefault(sha1, []).append(text or '')
        body_texts = {k: '\n'.join(v) for k, v in body_texts.items()}
        x = {'q': {'query': q}, 'used': used, 'pool': pool, 'gold': '', 'spans': []}
        base, _idf = srv.R.base_scores(x)
        scored = srv.R.answer_type_scores(x, base)
        s_base = para_row(scored, TARGET_PARA)
        after_time, time_changed, time_meta = srv.rerank_paragraphs_time(
            scored, intent, pconn)
        s_time = para_row(after_time, TARGET_PARA)
        after_phrase = after_time
        phrase_meta = {'changed': False}
        if srv.phrase_candidates(q):
            after_phrase, _pc, phrase_meta = srv.rerank_paragraphs_phrase(
                after_time, q, pconn, body_texts=body_texts)
        s_phrase = para_row(after_phrase, TARGET_PARA)
        before_factor_score = s_phrase['score'] if s_phrase else None
        factor = factors.get(TARGET, 1.0)
        after_tree, tree_changed, tree_meta = srv.rerank_paragraphs_entity_tree(
            after_phrase, q, pconn)
        s_tree = para_row(after_tree, TARGET_PARA)
        after_entity, entity_changed, entity_meta = srv.rerank_paragraphs_entities(
            after_tree, q, pconn)
        s_entity = para_row(after_entity, TARGET_PARA)
        final_select = srv.R.select(after_entity, topk=len(after_entity), cap=2)
        # Citation list as /ask actually returns it (includes dedupe and补齐).
        citations, _u, _sem, _h, _pool_n, ask_meta = srv.retrieve_for_ask(q)
        citation_index = next((i + 1 for i, item in enumerate(citations)
                               if int(item.get('para_id')) == TARGET_PARA), None)
        sixth_para = None
        if len(final_select) >= 6:
            score, para = final_select[5]
            sixth_para = {'final_score': float(score), 'para_id': para['para_id'],
                          'sha1': para['sha1'], 'title': para.get('title') or '',
                          'text_head': (para.get('text') or '')[:160]}
        target_final = s_entity['score'] if s_entity else None
        payload = {
            'generated_at_utc': datetime.now(timezone.utc).isoformat(),
            'server_version': srv.VERSION,
            'server_sha256': hashlib.sha256(SERVER.read_bytes()).hexdigest(),
            'ask_limit': srv.ENTITY_TREE_ASK_MAX_QUERY_CHARS,
            'qid': 'dev-001', 'query': q,
            'target_sha1': TARGET,
            'target_title': target_doc['title'],
            'semantics': semantics, 'hits': nhits, 'doc_pool': len(docs),
            'used': used,
            'document_chain': {
                'target': target_doc,
                'sixth_document_after_factor': sixth_doc,
                'note': 'BM25 越低越好；/ask 段落分越高越好，故文档侧等价用 utility=-bm25、乘后 utility=-bm25*factor，等价 bm25_after_factor=bm25*factor。',
            },
            'factor_diagnostic': tree_diag,
            'paragraph_chain': {
                'para_id': TARGET_PARA,
                'base_answer_type': s_base,
                'after_time': s_time,
                'after_phrase': s_phrase,
                'factor_for_document': factor,
                'factor_multiplied_explicitly': True,
                'score_before_factor': before_factor_score,
                'score_after_factor': (before_factor_score * factor
                                       if before_factor_score is not None else None),
                'after_tree_stage': s_tree,
                'after_entity_stage': s_entity,
                'factor_arithmetic_ok': (
                    s_tree is not None and before_factor_score is not None and
                    abs(s_tree['score'] - before_factor_score * factor) < 1e-9),
                'citation_position': citation_index,
                'sixth_paragraph_final': sixth_para,
                'sixth_gap_vs_target': (
                    (sixth_para['final_score'] - target_final)
                    if sixth_para and target_final is not None else None),
            },
            'time_meta': time_meta, 'phrase_meta': phrase_meta,
            'tree_meta': tree_meta, 'entity_meta': entity_meta,
            'ask_meta': ask_meta,
            'citations': [{'n': item['n'], 'para_id': item['para_id'],
                           'sha1': item['sha1'], 'title': item.get('title') or ''}
                          for item in citations],
        }
    finally:
        pconn.close(); dconn.close()
    atomic_json(OUT, payload)
    print(json.dumps({
        'ask_limit': payload['ask_limit'],
        'doc_bm25': target_doc['doc_bm25'],
        'doc_factor': target_doc['factor'],
        'doc_bm25_rank': target_doc['bm25_rank'],
        'doc_rank_after_factor': target_doc['rank_after_factor'],
        'doc_bm25_after_factor': target_doc['bm25_after_factor'],
        'para_before_factor': before_factor_score,
        'para_after_factor': payload['paragraph_chain']['score_after_factor'],
        'factor_arithmetic_ok': payload['paragraph_chain']['factor_arithmetic_ok'],
        'citation_position': citation_index,
        'sixth_doc': sixth_doc['sha1'][:10] if sixth_doc else None,
        'sixth_doc_bm25': sixth_doc['doc_bm25'] if sixth_doc else None,
        'sixth_para_score': sixth_para['final_score'] if sixth_para else None,
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
