#!/usr/bin/env python3
"""F1: merge v1 dev/test and v2 dev metrics plus gold-cleaning and UI checks."""
import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent.parent
F1 = PROJECT / 'rag/f1'
WORK = Path.home() / 'search3_work/rag'
V1_DEV = WORK / 'e1/e1b_metrics.json'
V1_TEST = WORK / 'e2/e2a_metrics.json'
V2_DEV = F1 / 'f1_v2_metrics.json'
GOLD = F1 / 'gold_clean_metrics.json'
UI = F1 / 'evidence/f1_test007_render.json'
OUT = F1 / 'f1_metrics.json'


def dev_block(m):
    return {
        'answer_rate': m['end_to_end']['answer_rate'],
        'answered': m['denominators']['answered'],
        'over_refusal': m['end_to_end']['over_refusal'],
        'refusal_accuracy': m['end_to_end']['refusal_accuracy_rate'],
        'under_refusal': m['end_to_end']['under_refusal'],
        'degraded': m['end_to_end']['degraded'],
        'support_micro': m['citation']['micro_support_rate'],
        'support_pairs': f"{m['citation']['support_count']}/{m['citation']['pair_count']}",
        'support_macro': m['citation']['macro_support_rate'],
        'term_coverage_all18': m['coverage']['term']['all18'],
        'term_coverage_answered': m['coverage']['term']['answered'],
        'judge_coverage_all18': m['coverage']['judge']['all18'],
        'judge_coverage_answered': m['coverage']['judge']['answered'],
        'claim_density': m['answer_shape']['claim_density'],
        'answer_chars': m['answer_shape']['answer_chars'],
        'failure_counts': m['failure_counts'],
    }


def main():
    v1 = json.loads(V1_DEV.read_text(encoding='utf-8'))
    v2 = json.loads(V2_DEV.read_text(encoding='utf-8'))
    test = json.loads(V1_TEST.read_text(encoding='utf-8'))
    gold = json.loads(GOLD.read_text(encoding='utf-8'))
    ui = json.loads(UI.read_text(encoding='utf-8-sig'))
    d1, d2 = dev_block(v1), dev_block(v2)
    out = {
        'f1_stage': 'gold-cleaning + stale-year UI badge; prompt v2 = failed experiment',
        'verdict': {
            'deliverables': ['gold_cleaning', 'frontend_stale_badge'],
            'prompt_v2': 'failed_experiment',
            'prompt_v2_demo_eligible': False,
            'prompt_v2_in_report_as_improvement': False,
            'demo_prompt_version': 'v1',
            'report_conclusion': (
                'prompt v2 caused repetition and hard-answering; retracted from demo and '
                'report conclusions. Time-staleness defence is kept only as the deterministic '
                'frontend badge.'),
        },
        'test_policy': {
            'test_metrics_version': 'v1',
            'v2_scope': 'dev only; queries_test.jsonl not read in F1',
            'queries_test_read_in_f1': False,
            'v1_test_source': str(V1_TEST),
        },
        'prompt': {
            'v1': 'default (RAG_PROMPT_VERSION unset/v1); test metrics belong to this',
            'v2': 'RAG_PROMPT_VERSION=v2; injects current date and stale-evidence rule',
            'v2_status': 'failed_experiment',
            'v2_retracted': True,
            'v2_demo_eligible': False,
            'v2_rules': v2['prompt_rules'],
            'unchanged': v2['untouched'],
            'judge_prompt_changed': False,
        },
        'dev_v1': d1,
        'dev_v2_failed_evidence': d2,
        'dev_delta_v2_failed_evidence': {
            'answer_rate': round(d2['answer_rate'] - d1['answer_rate'], 4),
            'answered': d2['answered'] - d1['answered'],
            'over_refusal': d2['over_refusal'] - d1['over_refusal'],
            'support_pairs': d2['support_pairs'],
            'term_coverage_all18_rate': round(
                d2['term_coverage_all18']['rate'] - d1['term_coverage_all18']['rate'], 4),
            'judge_coverage_all18_rate': round(
                d2['judge_coverage_all18']['rate'] - d1['judge_coverage_all18']['rate'], 4),
            'answer_chars_mean': round(
                d2['answer_chars']['mean'] - d1['answer_chars']['mean'], 1),
            'claim_density': round(d2['claim_density'] - d1['claim_density'], 3),
            'degraded': d2['degraded'] - d1['degraded'],
        },
        'dev_delta_notes': [
            'FAILED EXPERIMENT — v2 is a regression, not an improvement; do not demo or cite it as a result.',
            'dev-010: same facts split into statement + verbatim repeat (公共课3学分 twice, 必修课23学分 twice); judge 2/3 -> 0/3.',
            'dev-018: every sentence prefixed with “2017 年的问答显示…/相关问答显示…” as a literal reading of the year rule; judge 2/3 -> 1/3.',
            'dev-011: v1 refused (correct, evidence insufficient); v2 answered a partial window from another notice (first phase only, missing second phase and drop deadline); judge 0/3.',
            'Therefore answer_rate 15/18 -> 16/18 is one additional UNDER-refusal, not a gain; over_refusal 3 -> 2 is not an improvement.',
            'support 53/53 and higher term coverage come from repetition; they are not evidence of better answers.',
        ],
        'test_v1_reference': {
            'note': 'main run only; 1/24 exceeded the 60 s client budget (test-011) and is kept in the main figures',
            'end_to_end': test['end_to_end'],
            'citation': test['citation'],
            'coverage_term_all18': test['coverage']['term']['all18'],
            'coverage_judge_all18': test['coverage']['judge']['all18'],
            'answer_shape': test['answer_shape'],
            'retry_supplement': {
                'qid': 'test-011',
                'answered_on_120s_retry': True,
                'retry_total_s': 10.93,
                'supplementary_answer_rate': '12/18 (not the main figure)',
            },
        },
        'coverage_gold_cleaned': {
            'source': 'rag/e2/kappa_items.jsonl B-task (102 points)',
            'noise_confirmed': gold['noise_confirmed'],
            'noise_per_rule': gold['noise_per_rule'],
            'points_after_clean': gold['b_points_after_clean'],
            'human': {'raw': gold['human_coverage']['before'],
                      'cleaned': gold['human_coverage']['after']},
            'judge': {'raw': gold['judge_coverage']['before'],
                      'cleaned': gold['judge_coverage']['after']},
            'reviewed_not_noise': gold['reviewed_not_noise'],
            'borderline_confirm_n': ['B-0067'],
        },
        'frontend_stale_badge': {
            'rule': 'source-card year < 2024 -> yellow "信息为 N 年前，可能已过期"',
            'year_source': 'title/url first, fall back to citation text',
            'verification': 'test-007 citations replayed from rag/e2/e2a_answers.jsonl (no /ask call)',
            'render': ui['render'],
            'screenshot': str(PROJECT / 'rag/f1/screenshots/f1_test007_stale.png'),
        },
        'integrity': {
            'v1_artifacts_untouched': ['rag/e1/e1b_answers.jsonl', 'rag/e1/e1b_metrics.json',
                                        'rag/e2/e2a_answers.jsonl', 'rag/e2/e2a_metrics.json'],
            'indexes_untouched': ['full_index_544615_simhash.sqlite', 'para_index_v1/para.sqlite'],
            'queries_files_untouched': ['queries_dev.jsonl', 'queries_test.jsonl'],
            'authoritative_server': 'rag/f1/server.py',
            'authoritative_ui': 'rag/f1/static/index.html',
        },
        'command_v2_failed_reproduction': v2['command'],
        'command_gold_clean': 'python3 rag/f1/f1_gold_clean.py',
        'command_metrics': 'python3 rag/f1/f1_build_metrics.py',
    }
    tmp = OUT.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(OUT)
    print(json.dumps({'dev_v1': {'answer_rate': d1['answer_rate'],
                                 'term': d1['term_coverage_all18']['rate'],
                                 'judge': d1['judge_coverage_all18']['rate']},
                      'dev_v2': {'answer_rate': d2['answer_rate'],
                                 'term': d2['term_coverage_all18']['rate'],
                                 'judge': d2['judge_coverage_all18']['rate']},
                      'delta_failed_experiment': out['dev_delta_v2_failed_evidence'],
                      'gold': out['coverage_gold_cleaned']['human']},
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
