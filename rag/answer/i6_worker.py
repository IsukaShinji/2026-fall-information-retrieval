#!/usr/bin/env python3
"""I6 isolated worker: one mechanism per process, reusing I1's offline entry."""
import argparse, atexit, json, math, os, sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
ANSWER = Path('/mnt/e/大学学习/大三/大三第一学期/智能信息检索导论/rag/answer')
sys.path.insert(0, str(ANSWER))
import i1_stopwords as i1

MODE = os.environ.get('I6_MODE', 'baseline')
K = int(os.environ.get('I6_K', '0'))
WEIGHT = float(os.environ.get('I6_W', '0'))
STATS_PATH = Path(os.environ['I6_STATS']) if os.environ.get('I6_STATS') else None
stats = {'mode': MODE, 'k': K, 'weight': WEIGHT, 'coverage_calls': 0,
         'and_probe_queries': [], 'cache_clears': 0}
ACTIVE_TARGET = None
_HAS_JIEBA = False
try:
    import jieba
    _HAS_JIEBA = True
except Exception:
    pass


def write_stats():
    if STATS_PATH is None:
        return
    tmp = STATS_PATH.with_name(STATS_PATH.name + '.tmp')
    tmp.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, STATS_PATH)


atexit.register(write_stats)


def clear_runtime_caches(server):
    for name in ('PLAN_CACHE', 'DF_CACHE', 'SNIPPET_CACHE', 'DATE_CACHE',
                 'PAGE_CLASS_CACHE', 'ENTITY_TEXT_CACHE', 'ENTITY_SCAN_CACHE'):
        cache = getattr(server, name, None)
        if cache is not None and hasattr(cache, 'clear'):
            cache.clear()
    stats['cache_clears'] += 1


def tokens(text):
    if _HAS_JIEBA:
        return [t.strip() for t in jieba.cut(text or '') if t.strip()]
    return [t for t in (text or '').split() if t]


def apply_coverage(server, x, scored):
    used = list(dict.fromkeys(x.get('used') or []))
    if not used:
        return scored
    pool = x.get('pool') or []
    doc_sets = [set(tokens(p.get('text') or '')) for p in pool]
    n = len(doc_sets)
    df = Counter()
    for terms in doc_sets:
        df.update(term for term in used if term in terms)
    idf = {term: math.log(1 + (n - df.get(term, 0) + 0.5) /
                          (df.get(term, 0) + 0.5))
           for term in used if df.get(term, 0) > 0}
    rare = sorted(idf, key=lambda term: (-idf[term], used.index(term)))[:K]
    denom = sum(idf[t] for t in rare)
    if not rare or denom <= 0:
        return scored
    stat_terms = set(stats.setdefault('coverage_terms', []))
    stat_terms.update(rare)
    stats['coverage_terms'] = sorted(stat_terms)
    stats['coverage_calls'] += 1
    out = []
    for (score, para), terms in zip(scored, doc_sets):
        coverage = sum(idf[t] for t in rare if t in terms) / denom
        out.append((float(score) + WEIGHT * coverage, para))
    return out


def patch_i6_1(server):
    original_scores = server.R.answer_type_scores

    def coverage_scores(x, base, bonus=0.15):
        return apply_coverage(server, x, original_scores(x, base, bonus=bonus))

    server.R.answer_type_scores = coverage_scores
    stats['patched_answer_type_scores'] = True


def patch_i6_2(server):
    original_fast = server.fast_query
    original_search = server.Q.search
    state = {'query': None, 'used': [], 'or_expr': None, 'and_expr': None,
             'and_hits': 0, 'terms': []}

    def fast_query(conn, query, *args, **kwargs):
        result = original_fast(conn, query, *args, **kwargs)
        original, used, expr, semantics, hits = result
        state.update(query=query, used=list(used), or_expr=expr,
                     and_expr=None, and_hits=0, terms=[])
        unique = list(dict.fromkeys(used))
        if semantics == 'OR' and len(unique) >= 4:
            counts = []
            for term in unique:
                try:
                    count = server.Q.count_hits(conn, server.Q.quote(term))
                except Exception:
                    count = 0
                if count > 0:
                    counts.append((count, term))
            terms = [term for _count, term in sorted(counts)[:4]]
            and_expr = ' '.join(server.Q.quote(term) for term in terms)
            and_hits = server.Q.count_hits(conn, and_expr) if terms else 0
            if len(terms) >= 3 and and_hits >= 10:
                state.update(and_expr=and_expr, and_hits=and_hits, terms=terms)
        stats['and_probe_queries'].append({
            'query': query, 'or_hits': hits, 'used_count': len(unique),
            'accepted': bool(state['and_expr']), 'and_hits': state['and_hits'],
            'terms': state['terms']})
        return result

    def search(conn, expr, limit, tw, bw=1.0):
        rows = original_search(conn, expr, limit, tw, bw)
        if not state.get('and_expr') or expr != state.get('or_expr'):
            return rows
        extra = original_search(conn, state['and_expr'], limit, tw, bw)
        merged, seen = [], set()
        for row in list(extra) + list(rows):
            if row[0] in seen:
                continue
            seen.add(row[0])
            merged.append(row)
            if len(merged) >= limit:
                break
        return merged

    server.fast_query = fast_query
    server.Q.search = search
    stats['patched_fast_query_and_search'] = True


original_configure = i1.configure_variant


def configure_variant(server, target_words):
    global ACTIVE_TARGET
    target = original_configure(server, target_words)
    ACTIVE_TARGET = frozenset(target_words)
    clear_runtime_caches(server)
    if len(target) != 122:
        raise AssertionError(f'S1 expected 122 words, got {len(target)}')
    if server.Q.DOMAIN_STOP != frozenset(target_words):
        raise AssertionError('DOMAIN_STOP is not the target S1 set')
    if MODE == 'i6_1':
        patch_i6_1(server)
    elif MODE == 'i6_2':
        patch_i6_2(server)
    elif MODE != 'baseline':
        raise SystemExit('unknown I6_MODE: ' + MODE)
    return target


i1.configure_variant = configure_variant
original_probe = i1.probe_query


# Assert the active S1 set on every query without depending on closure state.
def probe_query(server, query):
    clear_runtime_caches(server)
    if ACTIVE_TARGET is None or server.Q.DOMAIN_STOP != ACTIVE_TARGET or len(ACTIVE_TARGET) != 122:
        raise AssertionError('DOMAIN_STOP is not the exact S1(122) set')
    return original_probe(server, query)


i1.probe_query = probe_query


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', required=True)
    parser.add_argument('--wordlist', required=True)
    parser.add_argument('--worker-out', required=True)
    args = parser.parse_args()
    i1.worker_main(args)


if __name__ == '__main__':
    main()
