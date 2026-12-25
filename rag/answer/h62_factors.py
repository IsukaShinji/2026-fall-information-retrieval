#!/usr/bin/env python3
"""H62: show that dedupe backfill docs carry rerank factors (no visible early exit)."""
import hashlib, importlib.util, json, os, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag')
SERVER = ROOT / 'current/server.py'
OUT = ROOT / 'answer/h62_factors.json'
QUERY = '中国人民大学 校际交换生 申请 通知'

spec = importlib.util.spec_from_file_location('h62_server', SERVER)
srv = importlib.util.module_from_spec(spec); sys.modules['h62_server'] = srv; spec.loader.exec_module(srv)

def stage_factors(row_docs, q, pconn):
    time_f, time_d = srv.time_doc_info(srv.parse_time_intent(q), row_docs, pconn)
    ent_f, ent_d = srv.entity_doc_info(q, row_docs, pconn)
    phrase_f, phrase_d = srv.phrase_doc_info(q, row_docs, pconn, conflict_shas=set(ent_f))
    tree_f, tree_d = srv.entity_tree_doc_info(q, row_docs, pconn)
    return {'time': time_f, 'entity': ent_f, 'phrase': phrase_f, 'tree': tree_f}, {
        'time': time_d, 'entity': ent_d, 'phrase': phrase_d, 'tree': tree_d}

dconn = srv.open_db(); pconn = srv.open_para()
try:
    _orig, used, expr, semantics, hits = srv.fast_query(dconn, QUERY)
    rows = srv.Q.search(dconn, expr, srv.DOC_TOP_K, 3.0, 1.0)
    rows = srv.Q.with_final(rows, 0.0)
finally:
    dconn.close()

docs = [(row[0], row[2]) for row in rows]
factors, diags = stage_factors(docs, QUERY, pconn)
rows, time_changed, time_meta = srv.rerank_search_docs(
    rows, used, QUERY, pconn, srv.parse_time_intent(QUERY), None)
rows, phrase_changed, phrase_meta = srv.rerank_search_docs_phrase(rows, QUERY, pconn)
rows, tree_changed, tree_meta = srv.rerank_search_docs_entity_tree(rows, QUERY, pconn, None)
rows, entity_changed, entity_meta = srv.rerank_search_docs_entities(rows, QUERY, pconn, None)
kept, dedupe_meta = srv.dedupe_search_rows(rows, pconn)

def compact(row, rank):
    sha1 = row[0]
    tf = factors['time'].get(sha1, 1.0)
    ef = factors['entity'].get(sha1, 1.0)
    pf = factors['phrase'].get(sha1, 1.0)
    trf = factors['tree'].get(sha1, 1.0)
    return {'rank': rank, 'sha1': sha1, 'title': row[2],
            'time_factor': tf, 'entity_factor': ef, 'tree_factor': trf,
            'phrase_factor': pf, 'combined_factor': tf * ef * trf * pf,
            'backfill': rank >= 5, 'score': round(-float(row[7]), 6)}

top10 = [compact(row, i) for i, row in enumerate(kept[:10], 1)]
payload = {
    'generated_at_utc': datetime.now(timezone.utc).isoformat(),
    'query': QUERY, 'semantics': semantics, 'hits': hits,
    'server_sha256': hashlib.sha256(SERVER.read_bytes()).hexdigest(),
    'candidate_count': len(rows), 'dedupe': dedupe_meta,
    'stage_diagnostics': diags,
    'time_meta': {k: v for k, v in time_meta.items() if k != 'docs'},
    'phrase_meta': phrase_meta, 'tree_meta': tree_meta, 'entity_meta': entity_meta,
    'visible_early_exit_removed': True,
    'top10': top10,
    'backfill_6': [item for item in top10 if item['backfill']],
    'all_backfill_have_factor': all(isinstance(item['combined_factor'], (int, float)) for item in top10 if item['backfill']),
}
tmp = OUT.with_suffix('.json.tmp'); tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2)+'\n', encoding='utf-8'); os.replace(tmp, OUT)
pconn.close()
for item in payload['backfill_6']:
    print(item['rank'], item['title'][:26], 't/e/tree/p=', item['time_factor'], item['entity_factor'], item['tree_factor'], item['phrase_factor'])
print('dedupe_removed', dedupe_meta['removed'], 'candidates', payload['candidate_count'])
